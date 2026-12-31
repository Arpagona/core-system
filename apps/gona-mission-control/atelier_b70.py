"""L'Atelier — Salle technique B70 : télémétrie réelle du GPU, en lecture seule.

Petite annexe de L'Atelier (mode RÉEL) : la carte Intel Arc Pro B70 du Ryzen
(PCI 8086:e223, pilote xe) est suivie par des sources que le service peut lire
sans droit supplémentaire, sans outil privilégié et sans action matérielle :

  * températures  : /sys/class/drm/card*/device/hwmon/hwmon*/temp*_input (+ _label)
  * ventilateur   : même hwmon, fan1_input (tr/min) — absent => « inconnu », jamais 0 inventé
  * fréquence     : tile0/gt0/freq0/act_freq
  * VRAM occupée  : /proc/<pid>/fdinfo/* (drm-total-vram0) des clients du GPU
  * occupation    : /proc/<pid>/fdinfo/* (drm-cycles-<moteur> / drm-total-cycles-<moteur>),
                    calculée sur l'intervalle entre deux relevés ; rien n'est envoyé au GPU
  * services      : API Prometheus locale du moteur d'inférence (vLLM, 127.0.0.1:8022)
                    => requêtes en cours, requêtes en attente, modèle, état du moteur

Règles :
  - aucune écriture : ni sysfs, ni /proc, ni service ; aucun appel de complétion ;
  - aucune donnée sensible : nom court du processus (comm), VRAM, modèle servi ;
  - valeur absente => None + avertissement explicite, jamais une valeur fictive ;
  - état distingué : « actif » (calcul en cours), « charge » (modèle en mémoire, au repos),
    « arrete » (aucun calcul, aucun modèle chargé), « inconnu » (mesure indisponible).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PARIS = ZoneInfo('Europe/Paris')

PCI_DEFAUT = '8086:e223'          # Intel Arc Pro B70 (Battlemage G31, pilote xe)
NOM_DEFAUT = 'Intel Arc Pro B70'
MOTEURS = ('ccs', 'rcs', 'bcs', 'vcs', 'vecs')
SEUIL_ACTIF_PCT = 5.0             # occupation GPU minimale pour dire « actif »
SEUIL_VRAM_RESIDENTE_MIB = 128    # au-delà : un modèle est chargé en VRAM

# Libellés lisibles des processus qui ouvrent le GPU (jamais la ligne de commande).
SERVICES_CONNUS = (
    (re.compile(r'^(VLLM::|vllm)', re.I), 'vllm', 'vLLM — moteur d’inférence local', 'calcul'),
    (re.compile(r'^(Xwayland|gnome-shell|mutter)', re.I), 'affichage', 'Affichage du bureau (Xwayland)', 'affichage'),
    (re.compile(r'^(chrome|chromium|firefox)', re.I), 'navigateur', 'Navigateur (affichage)', 'affichage'),
)


def _iso(ts):
    return datetime.fromtimestamp(float(ts), PARIS).isoformat(timespec='seconds')


def _lire(chemin):
    try:
        return Path(chemin).read_text(encoding='utf-8', errors='replace').strip()
    except (OSError, ValueError):
        return None


def _entier(txt):
    if txt is None:
        return None
    m = re.match(r'^\s*(-?\d+)', str(txt))
    return int(m.group(1)) if m else None


def _mib(kib):
    return None if kib is None else round(kib / 1024.0, 1)


class Config:
    """Sources de la sonde. Variables d'environnement : bancs de test et Atlas durci."""

    def __init__(self, sysfs=None, proc=None, vllm_url=None, pci=None, ttl=None, timeout=None):
        self.sysfs = Path(sysfs or os.environ.get('ATELIER_B70_SYSFS') or '/sys')
        self.proc = Path(proc or os.environ.get('ATELIER_B70_PROC') or '/proc')
        self.vllm_url = (vllm_url or os.environ.get('ATELIER_B70_VLLM_URL') or 'http://127.0.0.1:8022').rstrip('/')
        self.pci = (pci or os.environ.get('ATELIER_B70_PCI') or PCI_DEFAUT).lower()
        self.ttl = float(ttl if ttl is not None else (os.environ.get('ATELIER_B70_TTL') or 1.5))
        self.timeout = float(timeout if timeout is not None else (os.environ.get('ATELIER_B70_TIMEOUT') or 1.2))


# -- découverte de la carte ------------------------------------------------------------------------
def trouver_carte(cfg):
    """Carte dont l'identifiant PCI correspond à la B70 (jamais l'iGPU AMD voisin)."""
    cartes, trouvee = [], None
    base = cfg.sysfs / 'class' / 'drm'
    try:
        entrees = sorted(base.glob('card[0-9]*'))
    except OSError:
        entrees = []
    for c in entrees:
        dev = c / 'device'
        uevent = _lire(dev / 'uevent') or ''
        m = re.search(r'^PCI_ID=([0-9A-Fa-f]{4}):([0-9A-Fa-f]{4})', uevent, re.M)
        if not m:
            continue
        pci_id = ('%s:%s' % (m.group(1), m.group(2))).lower()
        slot = None
        ms = re.search(r'^PCI_SLOT_NAME=([0-9:.]+)', uevent, re.M)
        if ms:
            slot = ms.group(1)
        pilote = os.path.basename(os.path.realpath(dev / 'driver')) if (dev / 'driver').exists() else None
        info = {'carte': c.name, 'id_pci': pci_id, 'slot': slot, 'pilote': pilote, 'device': str(dev)}
        cartes.append(info)
        if pci_id == cfg.pci and trouvee is None:
            trouvee = info
    return trouvee, cartes


def _hwmon(dev):
    """Températures (°C) et ventilateur (tr/min) du hwmon de la carte."""
    res = {'temperatures': {}, 'temp_max_c': None, 'ventilateur_rpm': None, 'source': None}
    hw = Path(dev) / 'hwmon'
    try:
        dossiers = sorted(hw.glob('hwmon[0-9]*'))
    except OSError:
        dossiers = []
    if not dossiers:
        return res
    res['source'] = str(dossiers[0])
    for h in dossiers:
        for f in sorted(h.glob('temp*_input')):
            brut = _entier(_lire(f))
            if brut is None:
                continue
            nom = (_lire(str(f).replace('_input', '_label')) or f.stem.replace('_input', '')).strip()
            res['temperatures'][nom] = round(brut / 1000.0, 1)
            crit = _entier(_lire(str(f).replace('_input', '_crit')))
            if crit is not None:
                res['temperatures'].setdefault('_crit_' + nom, round(crit / 1000.0, 1))
        rpm = _entier(_lire(h / 'fan1_input'))
        if rpm is not None and res['ventilateur_rpm'] is None:
            res['ventilateur_rpm'] = rpm
    if res['temperatures'].get('pkg') is not None:
        res['temp_max_c'] = res['temperatures'].get('_crit_pkg')
    elif res['temperatures'].get('vram') is not None:
        res['temp_max_c'] = res['temperatures'].get('_crit_vram')
    return res


def _frequence(dev):
    for gt in ('tile0/gt0', 'tile0/gt1'):
        v = _entier(_lire(Path(dev) / gt / 'freq0' / 'act_freq'))
        if v is not None:
            return v
    return None


def _vram_totale(cfg, slot):
    """Capacité VRAM = plus grande fenêtre mémoire PCI (BAR) de la carte, en Kio."""
    if not slot:
        return None
    txt = _lire(cfg.sysfs / 'bus' / 'pci' / 'devices' / slot / 'resource')
    if not txt:
        return None
    plus_grande = 0
    # Les six BAR et la ROM (7 premières lignes) ; au-delà = fenêtres de pont PCI, pas la VRAM.
    for ligne in txt.splitlines()[:7]:
        m = re.match(r'^(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)', ligne.strip())
        if not m:
            continue
        debut, fin = int(m.group(1), 16), int(m.group(2), 16)
        if fin > debut:
            plus_grande = max(plus_grande, fin - debut + 1)
    if plus_grande >= 1024 ** 3:       # au moins 1 Gio : c'est l'ouverture VRAM, pas un petit BAR
        return plus_grande // 1024
    return None


def _classer(comm):
    for motif, cle, nom, role in SERVICES_CONNUS:
        if motif.search(comm or ''):
            return cle, nom, role
    return 'processus', 'Processus utilisant le GPU', 'calcul'


def _clients_gpu(cfg, slot, etat_prec, maintenant):
    """Clients qui ont la carte ouverte : VRAM résidente + occupation par moteur (deltas)."""
    clients = {}
    if not slot:
        return clients
    marque = 'drm-pdev:\t%s' % slot
    try:
        fichiers = list(cfg.proc.glob('[0-9]*/fdinfo/*'))
    except OSError:
        fichiers = []
    for f in fichiers:
        try:
            contenu = f.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        if marque not in contenu:
            continue
        pid = f.parts[-3]
        vram = None
        cycles = {}
        totaux = {}
        for ligne in contenu.splitlines():
            if ':' not in ligne:
                continue
            cle, val = ligne.split(':', 1)
            cle, val = cle.strip(), val.strip()
            if cle == 'drm-total-vram0':
                vram = _entier(val)
            elif cle.startswith('drm-cycles-') and cle[len('drm-cycles-'):] in MOTEURS:
                cycles[cle[len('drm-cycles-'):]] = _entier(val)
            elif cle.startswith('drm-total-cycles-') and cle[len('drm-total-cycles-'):] in MOTEURS:
                totaux[cle[len('drm-total-cycles-'):]] = _entier(val)
        if vram is None and not cycles:
            continue
        comm = _lire(cfg.proc / pid / 'comm') or 'processus'
        c = clients.setdefault(pid, {'pid': pid, 'comm': comm, 'vram_kib': 0,
                                     'moteurs': {}, 'total': None})
        c['vram_kib'] += max(0, vram or 0)
        for eng, val in cycles.items():
            if val is None or totaux.get(eng) is None:
                continue
            # Un processus ouvre parfois plusieurs descripteurs ; on garde le maximum par moteur
            # (un second descripteur inactif ne doit pas écraser le compteur du premier).
            c['moteurs'][eng] = max(c['moteurs'].get(eng) or 0, val)
            c['total'] = max(c['total'] or 0, totaux[eng])
    # occupation sur l'intervalle écoulé depuis le relevé précédent (par processus)
    occupe, reference = 0, 0
    for pid, c in clients.items():
        prec = (etat_prec or {}).get(pid)
        delta_busy_max, delta_total = None, None
        if prec and c.get('total') is not None and prec.get('total') is not None:
            delta_total = c['total'] - prec['total']
            for eng, val in c['moteurs'].items():
                avant = (prec.get('moteurs') or {}).get(eng)
                if avant is None or delta_total <= 0:
                    continue
                d = val - avant
                if d >= 0 and (delta_busy_max is None or d > delta_busy_max):
                    delta_busy_max = d
        if delta_total and delta_total > 0 and delta_busy_max is not None:
            occupe += max(0, min(delta_total, delta_busy_max))
            reference = max(reference, delta_total)
        c['occupation_pct'] = (round(100.0 * min(delta_total, delta_busy_max) / delta_total, 1)
                               if delta_total and delta_total > 0 and delta_busy_max is not None else None)
    occupation = None
    if reference > 0:
        occupation = round(min(100.0, 100.0 * occupe / reference), 1)
    return clients, occupation


def _prometheus(txt):
    """Lit les séries vllm:* utiles (labels simples : engine, model_name, sleep_state, finished_reason)."""
    valeurs = {}
    for ligne in (txt or '').splitlines():
        if not ligne.startswith('vllm:'):
            continue
        m = re.match(r'^([a-zA-Z0-9_:]+)(\{([^}]*)\})?\s+([0-9eE+\-.]+)\s*$', ligne)
        if not m:
            continue
        nom, labels_bruts, val = m.group(1), m.group(3) or '', float(m.group(4))
        labels = dict(re.findall(r'(\w+)="([^"]*)"', labels_bruts))
        valeurs.setdefault(nom, []).append((labels, val))
    return valeurs


def _http_json(url, timeout):
    req = urllib.request.Request(url, headers={'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b'{}')
    except (urllib.error.URLError, OSError, ValueError):
        return None


def _inference(cfg, timeout=None):
    """Service d'inférence local : requêtes en cours/attente, moteur éveillé, modèles servis."""
    timeout = cfg.timeout if timeout is None else timeout
    res = {'disponible': False, 'raison': None, 'url': cfg.vllm_url,
           'requetes_en_cours': None, 'requetes_en_attente': None,
           'moteur_eveille': None, 'modele': None, 'modeles': [], 'requetes_terminees': None}
    req = urllib.request.Request(cfg.vllm_url + '/metrics', headers={'Accept': 'text/plain'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            texte = r.read().decode('utf-8', 'replace')
    except (urllib.error.URLError, OSError) as e:
        res['raison'] = 'moteur d’inférence injoignable (%s)' % type(e).__name__
        return res
    v = _prometheus(texte)
    courant = v.get('vllm:num_requests_running') or []
    attente = v.get('vllm:num_requests_waiting') or []
    eveil = [val for lab, val in (v.get('vllm:engine_sleep_state') or []) if lab.get('sleep_state') == 'awake']
    succes = v.get('vllm:request_success_total') or []
    modeles = sorted({lab.get('model_name') for lab, _ in courant + attente + succes if lab.get('model_name')})
    res['disponible'] = True
    res['requetes_en_cours'] = int(sum(val for _, val in courant)) if courant else None
    res['requetes_en_attente'] = int(sum(val for _, val in attente)) if attente else None
    res['moteur_eveille'] = bool(eveil and max(eveil) >= 1) if eveil else None
    res['requetes_terminees'] = int(sum(val for _, val in succes)) if succes else None
    res['modele'] = modeles[0] if modeles else None
    res['modeles'] = modeles
    api = _http_json(cfg.vllm_url + '/v1/models', timeout)
    if isinstance(api, dict) and isinstance(api.get('data'), list):
        noms = [m.get('id') for m in api['data'] if isinstance(m, dict) and m.get('id')]
        if noms:
            res['modeles'] = sorted(set(res['modeles']) | set(noms))
    return res


class Sonde:
    """Sonde unique : garde le relevé précédent pour calculer l'occupation sur l'intervalle."""

    def __init__(self, cfg=None):
        self.cfg = cfg or Config()
        self.verrou = threading.Lock()
        self.etat_clients = None
        self.dernier = None
        self.dernier_mono = None
        self.dernier_releve = None

    # -- mesures brutes -------------------------------------------------------------------------
    def mesurer(self, maintenant=None, fetch=None):
        cfg = self.cfg
        maintenant = time.time() if maintenant is None else float(maintenant)
        carte, cartes = trouver_carte(cfg)
        avert, sources = [], []
        if not carte:
            return {
                'ok': True, 'disponible': False, 'demo': False,
                'raison': 'GPU B70 introuvable (aucune carte PCI %s sous %s)' % (cfg.pci, cfg.sysfs / 'class' / 'drm'),
                'cartes_vues': [c['id_pci'] for c in cartes],
                'releve_at': _iso(maintenant), 'epoch': maintenant, 'avertissements': avert,
            }
        dev = carte['device']
        hw = _hwmon(dev)
        if hw['source']:
            sources.append(hw['source'])
        freq = _frequence(dev)
        vram_tot = _vram_totale(cfg, carte['slot'])
        with self.verrou:
            if self.etat_clients is None:
                # Premier relevé : une courte prise (≈ 0,22 s) pour avoir une occupation réelle
                # tout de suite, sans attendre le relevé suivant. Aucun envoi au GPU.
                premiers, _ = _clients_gpu(cfg, carte['slot'], None, maintenant)
                self.etat_clients = {pid: {'comm': c['comm'], 'vram_kib': c['vram_kib'],
                                           'moteurs': dict(c['moteurs']), 'total': c['total'],
                                           'occupation_pct': c.get('occupation_pct')}
                                     for pid, c in premiers.items()}
                time.sleep(0.22)
                clients, occupation = _clients_gpu(cfg, carte['slot'], self.etat_clients, time.time())
                intervalle = 0.2
            else:
                clients, occupation = _clients_gpu(cfg, carte['slot'], self.etat_clients, maintenant)
                intervalle = None if self.dernier_releve is None else round(maintenant - self.dernier_releve, 2)
            self.etat_clients = {pid: {'comm': c['comm'], 'vram_kib': c['vram_kib'],
                                       'moteurs': dict(c['moteurs']), 'total': c['total'],
                                       'occupation_pct': c.get('occupation_pct')}
                                 for pid, c in clients.items()}
            self.dernier_releve = maintenant
        inf = _inference(cfg) if fetch is None else fetch(cfg)
        if inf.get('disponible'):
            sources.append(cfg.vllm_url + '/metrics')

        # -- mise en forme honnête (None quand la mesure manque) --------------------------------
        temp = hw['temperatures'].get('pkg')
        temp_vram = hw['temperatures'].get('vram')
        if temp is None and temp_vram is None:
            avert.append('Température indisponible : aucun capteur hwmon lisible.')
        rpm = hw['ventilateur_rpm']
        vent = {'rpm': rpm,
                'etat': ('inconnu' if rpm is None else ('tourne' if rpm > 0 else 'arrete'))}
        if rpm is None:
            avert.append('Capteur de ventilateur absent : l’animation est remplacée par le voyant de calcul.')
        elif rpm == 0:
            avert.append('Ventilateur arrêté : vitesse mesurée à 0 tr/min.')

        vram_kib = sum(c['vram_kib'] for c in clients.values())
        vram = {'utilisee_mib': _mib(vram_kib) if clients else None,
                'totale_mib': _mib(vram_tot) if vram_tot else None}
        if vram_tot:
            vram['pourcentage'] = round(100.0 * vram_kib / vram_tot, 1)
        else:
            vram['pourcentage'] = None
            avert.append('Capacité VRAM totale non lisible (fenêtre PCI absente).')

        services = []
        vram_inf = 0
        for cle, nom, role in (('vllm', 'vLLM — moteur d’inférence local', 'calcul'),
                               ('affichage', 'Affichage du bureau (Xwayland)', 'affichage'),
                               ('navigateur', 'Navigateur (affichage)', 'affichage'),
                               ('processus', 'Processus utilisant le GPU', 'calcul')):
            pids = [c for c in clients.values() if _classer(c['comm'])[0] == cle]
            if not pids:
                continue
            mib = _mib(sum(c['vram_kib'] for c in pids))
            occ = max([c.get('occupation_pct') or 0 for c in pids] or [0])
            services.append({
                'cle': cle, 'nom': nom, 'role': role,
                'processus': sorted({c['comm'] for c in pids}),
                'vram_mib': mib, 'occupation_pct': (occ if any(c.get('occupation_pct') is not None for c in pids) else None),
                'pids': sorted(int(p) for p in (c['pid'] for c in pids)),
            })
            if cle == 'vllm':
                vram_inf += sum(c['vram_kib'] for c in pids)
        # état de l'inférence : complété par l'API du moteur quand elle répond
        if inf.get('disponible'):
            for s in services:
                if s['cle'] == 'vllm':
                    s['modeles'] = inf.get('modeles') or []
                    s['requetes_en_cours'] = inf.get('requetes_en_cours')
                    s['requetes_en_attente'] = inf.get('requetes_en_attente')
                    s['moteur_eveille'] = inf.get('moteur_eveille')
            if not any(s['cle'] == 'vllm' for s in services):
                services.append({'cle': 'vllm', 'nom': 'vLLM — moteur d’inférence local', 'role': 'calcul',
                                 'processus': [], 'vram_mib': None, 'occupation_pct': None,
                                 'modeles': inf.get('modeles') or [],
                                 'requetes_en_cours': inf.get('requetes_en_cours'),
                                 'requetes_en_attente': inf.get('requetes_en_attente'),
                                 'moteur_eveille': inf.get('moteur_eveille')})
        elif inf.get('raison'):
            avert.append('Service d’inférence : %s.' % inf['raison'])

        for s in services:
            s['actif'] = bool((s.get('requetes_en_cours') or 0) > 0 or
                              ((s.get('occupation_pct') or 0) >= SEUIL_ACTIF_PCT and s['role'] == 'calcul'))

        en_cours = inf.get('requetes_en_cours') if inf.get('disponible') else None
        charge_mib = _mib(vram_inf) if vram_inf else None
        actif = None
        if en_cours is not None or occupation is not None:
            actif = bool((en_cours or 0) > 0 or (occupation or 0) >= SEUIL_ACTIF_PCT)
        # « chargé » = un modèle réside en VRAM (processus d'inférence présent sur le GPU) et le
        # moteur n'est pas en veille ; sans processus d'inférence, rien n'est chargé.
        charge = bool((charge_mib or 0) >= SEUIL_VRAM_RESIDENTE_MIB and inf.get('moteur_eveille') is not False)
        if temp is None and occupation is None and en_cours is None:
            etat, etat_label = 'inconnu', 'état inconnu (mesures indisponibles)'
        elif actif:
            etat, etat_label = 'actif', 'actif — calcul en cours'
        elif charge:
            etat, etat_label = 'charge', 'chargé — au repos'
        elif actif is False:
            etat, etat_label = 'arrete', 'arrêté — aucun calcul'
        else:
            etat, etat_label = 'inconnu', 'état inconnu (activité non mesurable)'

        return {
            'ok': True, 'disponible': True, 'demo': False,
            'gpu': {'nom': NOM_DEFAUT, 'id_pci': carte['id_pci'], 'pci': carte['slot'],
                    'pilote': carte['pilote'], 'carte': carte['carte'],
                    'vram_declaree_mib': _mib(vram_tot) if vram_tot else None},
            'releve_at': _iso(maintenant), 'epoch': maintenant,
            'intervalle_s': intervalle,
            'temperature': {'courante_c': temp, 'vram_c': temp_vram, 'max_c': hw['temp_max_c'],
                            'source': 'hwmon %s (pkg)' % (Path(hw['source']).name if hw['source'] else '?')},
            'ventilateur': vent,
            'frequence_mhz': freq,
            'vram': vram,
            'activite': {'gpu_pct': occupation,
                         'requetes_en_cours': en_cours,
                         'requetes_en_attente': inf.get('requetes_en_attente') if inf.get('disponible') else None,
                         'mot_actif': SEUIL_ACTIF_PCT,
                         'source': 'fdinfo xe (cycles) + %s/metrics' % cfg.vllm_url if inf.get('disponible')
                                   else 'fdinfo xe (cycles)'},
            'etat': etat, 'etat_label': etat_label,
            'charge': charge, 'actif': actif,
            'modeles': (inf.get('modeles') or []) if inf.get('disponible') else [],
            'services': services,
            'inference': {'disponible': bool(inf.get('disponible')), 'url': cfg.vllm_url,
                          'raison': inf.get('raison'), 'modele': inf.get('modele'),
                          'requetes_terminees': inf.get('requetes_terminees')},
            'avertissements': avert,
            'sources': sources,
        }

    # -- relevé avec cache court et suppression de l'informatif interne ---------------------------
    def releve(self, maintenant=None, fetch=None):
        maintenant = time.time() if maintenant is None else float(maintenant)
        with self.verrou:
            if (self.dernier and self.dernier_mono is not None
                    and (time.monotonic() - self.dernier_mono) < self.cfg.ttl and fetch is None):
                copie = json.loads(json.dumps(self.dernier))
                copie['cache'] = True
                copie['age_s'] = round(maintenant - self.dernier['epoch'], 2)
                return copie
        releve = self.mesurer(maintenant=maintenant, fetch=fetch)
        with self.verrou:
            self.dernier = releve
            self.dernier_mono = time.monotonic()
        copie = json.loads(json.dumps(releve))
        copie['cache'] = False
        return copie


_SONDE = None
_VERROU_SONDE = threading.Lock()


def sonde():
    global _SONDE
    with _VERROU_SONDE:
        if _SONDE is None:
            _SONDE = Sonde()
        return _SONDE


def reinitialiser():
    """Pour les tests : oublie la sonde et son état (relevé précédent compris)."""
    global _SONDE
    with _VERROU_SONDE:
        _SONDE = None


def releve(cfg=None, etat=None, fetch=None, maintenant=None):
    """Relevé direct (sans cache) : utile aux tests et aux scripts de contrôle."""
    s = Sonde(cfg) if cfg is not None else sonde()
    if etat is not None:
        s.etat_clients = etat
    return s.mesurer(maintenant=maintenant, fetch=fetch)
