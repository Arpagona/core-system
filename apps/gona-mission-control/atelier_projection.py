"""L'Atelier — projection lecture seule du Kanban (banc porte 3).

Contrat de lecture (architecture 30/12/2026) :
- un seul magasin volatile par board (objets `Registre`), clés (board, task id) ;
- snapshot cohérent lu dans UNE transaction SQLite par board + curseur
  (`max(task_events.id)`, pagination des closes par (completed_at, id) décroissant) ;
- aucune écriture : connexions `file:...?mode=ro` + `pragma query_only=ON` ;
- aucun appel de modèle, aucune agrégation default/gona par titre ;
- données privées expurgées : pas de corps de carte, pas de prompt, pas de chemin
  brut, pas de question « À toi », pas de payload d'événement.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

try:  # même définition que la production : ce qui est un arrêt humain n'est jamais réécrit ici
    import kanban_attente as _kanban_attente
except Exception:  # pragma: no cover - le banc reste utilisable sans ce module
    _kanban_attente = None

# Modèle effectif et libellé lisible des workers : table centrale, repli id brut (30/12/2026).
import atelier_modeles as _modeles

PARIS = ZoneInfo('Europe/Paris')
BOARDS = ('gona', 'default')
SEUIL_ACTIVITE_S = 180
MAX_GENERATIONS = 4
RESUME_MAX = 180

# Motifs de sécurité : mêmes expressions que atoi.py (arrêt de sécurité inscrit
# en commentaire). Lecture seule, jamais levé ici.
SECURITE = re.compile(r"STOP\s+S[EÉ]CURIT[EÉ]|arr[eê]t\s+(?:de\s+)?s[eé]curit[eé]|collision", re.I)
SECURITE_LEVEE = re.compile(r"STOP\s+LEV[EÉ]|reprise autoris[eé]e|feu vert s[eé]curit[eé]", re.I)

# Zones rendues par la vue. `exception` et `archive` sont hors des cinq quais,
# toujours comptées et listées (aucun masquage silencieux).
ZONES = ('reception', 'production', 'atoi', 'reporte', 'termine', 'exception', 'archive')

ZONE_LABEL = {
    'reception': 'Réception',
    'production': 'Production',
    'atoi': 'À toi',
    'reporte': 'Reporté',
    'termine': 'Terminé',
    'exception': 'Exception à contrôler',
    'archive': 'Archive',
}

STATUTS_CONNUS = {'running', 'ready', 'todo', 'triage', 'blocked', 'scheduled', 'review',
                  'done', 'archived'}

# Événements qui ne prouvent aucun travail métier (un heartbeat ne prouve rien).
EVENTS_NON_METIER = {'heartbeat', 'spawned', 'worker_bound', 'owner_admitted', 'claimed',
                     'respawn_guarded', 'workspace_cleanup_deferred_shared', 'created',
                     'promoted', 'linked', 'attached', 'edited', 'assigned', 'dependency_wait',
                     'scheduled'}
EVENTS_ARRET_HUMAIN = ('human_stop_requested', 'human_stop_killed')
EVENTS_REPRISE = ('unblocked', 'completed', 'worker_result', 'claimed', 'promoted', 'archived')


class AtelierError(Exception):
    """Erreur de lecture ou de portée (jamais une écriture)."""


# -- configuration -------------------------------------------------------------------------------
@dataclass
class Config:
    boards: dict = field(default_factory=dict)
    qcm_dir: Path = field(default_factory=lambda: Path.home() / '.hermes' / 'profiles' / 'gpt5' / 'refonte' / 'qcm')

    @classmethod
    def defaut(cls):
        racine = Path(os.environ.get('ATELIER_KANBAN_ROOT') or (Path.home() / '.hermes' / 'kanban'))
        boards = {
            'gona': Path(os.environ.get('ATELIER_GONA_DB') or (racine / 'boards' / 'gona' / 'kanban.db')),
            'default': Path(os.environ.get('ATELIER_DEFAULT_DB') or (Path.home() / '.hermes' / 'kanban.db')),
        }
        qcm_dir = Path(os.environ.get('ATELIER_QCM_DIR')
                       or (Path.home() / '.hermes' / 'profiles' / 'gpt5' / 'refonte' / 'qcm'))
        return cls(boards=boards, qcm_dir=qcm_dir)

    def board_path(self, board):
        if board not in BOARDS:
            raise AtelierError('Board inconnu : %s' % board)
        p = Path(self.boards[board])
        if not p.is_file():
            raise AtelierError('Base Kanban introuvable pour %s' % board)
        return p


def _ro(path):
    """Connexion SQLite strictement lecture seule (URI mode=ro + query_only)."""
    con = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    con.execute('pragma query_only=ON')
    con.isolation_level = None
    return con


def _iso(ts):
    if not ts:
        return None
    try:
        return datetime.fromtimestamp(float(ts), PARIS).isoformat(timespec='seconds')
    except (OverflowError, OSError, ValueError):
        return None


_CHEMIN = re.compile(r'(?:~|/(?:home|media|mnt|opt|srv|usr|var|tmp|etc))[\w./\-@+]*')
_URL = re.compile(r'https?://\S+')


def expurger(texte, limite=RESUME_MAX):
    """Texte court, sans chemin absolu, sans URL, sans saut de ligne."""
    t = ' '.join(str(texte or '').split())
    t = _CHEMIN.sub('[chemin retiré]', t)
    t = _URL.sub('[lien retiré]', t)
    if len(t) > limite:
        t = t[:limite - 1].rstrip() + '…'
    return t


def _pid_vivant(pid):
    if not pid:
        return False
    try:
        stat = Path('/proc/%d/stat' % int(pid)).read_text()
    except OSError:
        return False
    r = stat.rfind(')')
    if r < 0:
        return False
    champs = stat[r + 2:].split()
    return bool(champs) and champs[0] not in ('Z', 'X')


def _token(obj):
    brut = json.dumps(obj, separators=(',', ':'), ensure_ascii=False).encode()
    return base64.urlsafe_b64encode(brut).decode().rstrip('=')


def _detoken(tok):
    if not isinstance(tok, str) or not tok or len(tok) > 400:
        raise AtelierError('Curseur invalide')
    pad = '=' * (-len(tok) % 4)
    try:
        return json.loads(base64.urlsafe_b64decode(tok + pad).decode())
    except Exception:
        raise AtelierError('Curseur invalide')


# -- À toi (lecture seule des liens et lots) -----------------------------------------------------
def lire_atoi(cfg):
    """Retourne (lots_ouverts_par_carte, verrous). Lecture de fichiers, aucune écriture."""
    dossier = Path(cfg.qcm_dir)
    lots = {}
    verrous = {}
    try:
        liens = json.loads((dossier / 'liens.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        liens = {}
    try:
        verrous = json.loads((dossier / 'verrous-securite.json').read_text(encoding='utf-8')) or {}
    except (OSError, ValueError):
        verrous = {}
    repondu = set()  # couples (lot, item) déjà répondus : même règle que qcm._complet
    try:
        for ligne in (dossier / 'answers.jsonl').read_text(encoding='utf-8').splitlines():
            if not ligne.strip():
                continue
            try:
                d = json.loads(ligne)
            except ValueError:
                continue
            if d.get('set') and d.get('item'):
                repondu.add((d['set'], d['item']))
    except OSError:
        pass
    if isinstance(liens, dict):
        for cle, v in liens.items():
            if not isinstance(v, dict) or v.get('etat') != 'ouvert':
                continue
            carte, lot = v.get('carte'), v.get('lot')
            if not carte or not lot or carte in lots:
                continue
            fichier = dossier / 'sets' / ('%s.json' % lot)
            if not fichier.is_file():
                continue
            try:
                d = json.loads(fichier.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            items = [i.get('id') for i in (d.get('items') or []) if isinstance(i, dict) and i.get('id')]
            if items and all((lot, i) in repondu for i in items):
                continue  # lot entièrement répondu : plus rien n'attend Thibaud
            lots[carte] = {'lot': lot, 'categorie': d.get('genre') or 'decision',
                           'origine': v.get('origine') or 'carte',
                           'items': len(items), 'repondus': sum(1 for i in items if (lot, i) in repondu)}
    return lots, verrous if isinstance(verrous, dict) else {}


def decisions_atoi(cfg, limite=6):
    """Réponses de Thibaud déjà enregistrées dans « À toi », par carte (lecture seule).

    Ne renvoie QUE le libellé du choix et l'heure : jamais le texte de la question
    (règle du 24/12 : la question vit uniquement dans « À toi »).
    Retourne {carte: [{'lot', 'item', 'choix', 'label', 'at'}...]} (les plus récentes en dernier).
    """
    dossier = Path(cfg.qcm_dir)
    try:
        liens = json.loads((dossier / 'liens.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(liens, dict):
        return {}
    lot_vers_carte = {}
    for v in liens.values():
        if isinstance(v, dict) and v.get('lot') and v.get('carte'):
            lot_vers_carte[v['lot']] = v['carte']
    libelles = {}

    def label(lot, item, choix, autre):
        if lot not in libelles:
            try:
                d = json.loads((dossier / 'sets' / ('%s.json' % lot)).read_text(encoding='utf-8'))
            except (OSError, ValueError):
                d = None
            m = {}
            for it in (d or {}).get('items') or []:
                if not isinstance(it, dict):
                    continue
                for c in it.get('choices') or []:
                    if isinstance(c, dict) and c.get('id'):
                        m[(it.get('id'), c['id'])] = str(c.get('label') or c['id'])
            libelles[lot] = m
        if choix == 'autre' and autre:
            return 'autre : ' + str(autre)[:180]
        return libelles[lot].get((item, choix)) or str(choix or 'réponse')

    out = {}
    try:
        lignes = (dossier / 'answers.jsonl').read_text(encoding='utf-8').splitlines()
    except OSError:
        return {}
    for ligne in lignes[-400:]:
        if not ligne.strip():
            continue
        try:
            d = json.loads(ligne)
        except ValueError:
            continue
        lot = d.get('set')
        carte = lot_vers_carte.get(lot)
        if not carte:
            continue
        ts = d.get('ts')
        try:
            at = datetime.fromisoformat(ts).replace(tzinfo=PARIS).isoformat(timespec='seconds') if ts else None
        except ValueError:
            at = None
        out.setdefault(carte, []).append({
            'lot': lot, 'item': d.get('item'), 'choix': d.get('choice'),
            'label': expurger(label(lot, d.get('item'), d.get('choice'), d.get('other')), 180), 'at': at,
        })
    for carte in list(out):
        out[carte] = out[carte][-limite:]
    return out


def _plan_du_run(payload):
    try:
        d = json.loads(payload or '{}')
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    note = str(d.get('note') or '')
    if 'MC_PLAN_V1' not in note:
        return None
    brut = note.split('MC_PLAN_V1', 1)[1].strip()
    try:
        p = json.loads(brut)
    except ValueError:
        return None
    if not isinstance(p, dict) or not isinstance(p.get('steps'), list):
        return None
    etapes = []
    for e in p.get('steps') or []:
        if isinstance(e, dict) and e.get('label'):
            etapes.append({'label': expurger(e.get('label'), 120), 'done': bool(e.get('done'))})
    return {'steps': etapes, 'next': expurger(p.get('next') or '', 120), 'faites': sum(1 for e in etapes if e['done']),
            'total': len(etapes)}


# -- registre par board --------------------------------------------------------------------------
class Registre:
    """Magasin volatile d'un board : snapshot cohérent + curseur, par génération."""

    def __init__(self, cfg, board):
        self.cfg = cfg
        self.board = board
        self.generations = {}      # gen -> {'cartes': {cle: carte}, 'closes': [(ca,id)], ...}
        self.generation = None
        self.construit = 0.0
        self.lectures = 0

    # -- lecture SQLite -------------------------------------------------------------------------
    def _lire(self, now, complement=None):
        path = self.cfg.board_path(self.board)
        lots, verrous = lire_atoi(self.cfg)
        con = _ro(path)
        try:
            con.execute('begin')  # transaction de lecture : instantané cohérent
            taches = con.execute(
                'select id,title,status,block_kind,assignee,tenant,created_by,created_at,started_at,'
                'completed_at,current_run_id,worker_pid,worker_started_at,last_heartbeat_at,'
                'scheduled_until,claim_lock,claim_expires,model_override,provider_override,result,'
                'consecutive_failures,last_failure_error,goal_mode,project_id from tasks').fetchall()
            liens_parente = {}
            try:
                for r in con.execute('select parent_id,child_id from task_links'):
                    liens_parente.setdefault(r['child_id'], []).append(r['parent_id'])
            except sqlite3.Error:
                pass
            tries = {}
            for r in con.execute('select id,task_id,profile,status,worker_pid,started_at,ended_at,'
                                 'last_heartbeat_at,outcome from task_runs'):
                tries[r['id']] = dict(r)
            priorites = {}
            try:  # colonne optionnelle : les schémas de test ne l'ont pas
                for r in con.execute('select id,priority from tasks'):
                    priorites[r['id']] = r['priority']
            except sqlite3.Error:
                priorites = {}
            max_event = con.execute('select coalesce(max(id),0) m from task_events').fetchone()['m']

            ouverts = [r['id'] for r in taches if r['status'] not in ('done', 'archived')]
            evts = {}
            plans = {}
            if ouverts:
                marques = ','.join('?' * len(ouverts))
                for r in con.execute(
                        'select id,task_id,run_id,kind,payload,created_at from task_events '
                        'where task_id in (%s) and (kind in (%s) or (kind=\'heartbeat\' and payload like \'%%MC_PLAN_V1%%\')) '
                        'order by id' % (marques, ','.join('?' * len(EVENTS_ARRET_HUMAIN + EVENTS_REPRISE))),
                        (*ouverts, *EVENTS_ARRET_HUMAIN, *EVENTS_REPRISE)):
                    evts.setdefault(r['task_id'], []).append(dict(r))
                    if r['kind'] == 'heartbeat':
                        p = _plan_du_run(r['payload'])
                        if p:
                            plans[r['task_id']] = dict(p, at=_iso(r['created_at']), run=r['run_id'])
                evts_business = {}
                for r in con.execute(
                        'select task_id,run_id,kind,created_at from task_events where task_id in (%s) '
                        'and kind not in (%s) order by id' % (marques, ','.join('?' * len(EVENTS_NON_METIER))),
                        (*ouverts, *sorted(EVENTS_NON_METIER))):
                    evts_business.setdefault(r['task_id'], []).append(dict(r))
            else:
                evts_business = {}
            preuves = {}
            for r in con.execute("select task_id,count(*) n from task_comments where body like 'MC_PROOF_V1%' group by 1"):
                preuves[r['task_id']] = r['n']
            completes = {r['task_id'] for r in con.execute("select distinct task_id from task_events where kind='completed'")}
            arrets = {}
            for tid in ouverts:
                if _kanban_attente is not None:
                    try:
                        arrets[tid] = bool(_kanban_attente.arret_humain(con, tid))
                    except Exception:
                        arrets[tid] = False
            secu_commentaires = {}
            for r in con.execute("select task_id,body from task_comments where body like '%curit%' or body like '%collision%'"):
                motif = secu_commentaires.get(r['task_id'], '')
                if SECURITE_LEVEE.search(r['body'] or ''):
                    motif = ''
                elif SECURITE.search(r['body'] or ''):
                    motif = 'arrêt de sécurité inscrit sur la carte'
                secu_commentaires[r['task_id']] = motif
            if complement is not None:
                complement(con, taches, tries)
            con.execute('rollback')
        finally:
            con.close()

        statuts = {r['id']: r['status'] for r in taches}
        cartes = {}
        for r in taches:
            cartes[self.board + '/' + r['id']] = self._classer(
                dict(r), statuts, liens_parente, tries, evts, evts_business, plans, preuves,
                secu_commentaires, lots, verrous, now, completes, arrets, priorites)
        return cartes, max_event, _iso(now)

    # -- classification -------------------------------------------------------------------------
    def _classer(self, t, statuts, liens_parente, tries, evts, evts_business, plans, preuves,
                 secu_commentaires, lots, verrous, now, completes=None, arrets=None, priorites=None):
        tid = t['id']
        status = t['status'] or 'inconnu'
        kind = t['block_kind']
        lot = lots.get(tid) if self.board == 'gona' else None
        verrou = (verrous.get(tid) or {}).get('motif') if isinstance(verrous.get(tid), dict) else None
        verrou = verrou or secu_commentaires.get(tid) or ''
        evenements = evts.get(tid, [])
        arret_humain = bool((arrets or {}).get(tid))
        if not arret_humain:
            arret_humain = any(e['kind'] in EVENTS_ARRET_HUMAIN for e in evenements)
        parents = liens_parente.get(tid, [])
        deps_ouvertes = [p for p in parents if statuts.get(p) not in (None, 'done', 'archived')]
        run = tries.get(t['current_run_id']) if t['current_run_id'] else None
        modele_effectif = _modeles.effectif(t.get('model_override'), t.get('provider_override'))

        zone, qualifier, raison, a_controler = 'exception', '', '', False
        badges = []
        if status not in STATUTS_CONNUS:
            qualifier = 'statut inconnu : %s' % status
            raison = 'statut non prévu par le contrat de lecture ; carte conservée et signalée'
            a_controler = True
        elif status == 'archived':
            zone, qualifier = 'archive', 'archive'
        elif verrou and status not in ('done',):
            zone, qualifier, raison = 'reporte', 'verrou de sécurité', expurger(verrou, 160)
            badges.append('protégé')
        elif arret_humain and status not in ('done',):
            zone, qualifier = 'reporte', 'arrêt humain'
            raison = 'arrêt demandé par Thibaud ; fiche conservée, lecture seule, jamais relancée ici'
            badges.append('protégé')
        elif status == 'done':
            resultat = (t.get('result') or '').strip()
            if completes is None or tid in completes:
                zone, qualifier = 'termine', 'livré'
            else:
                zone, qualifier = 'exception', 'clôturée sans événement completed'
                raison = 'statut done sans événement completed : clôture incohérente, hors réussites'
                a_controler = True
            if lot:
                qualifier += ' · geste en attente dans À toi'
                badges.append('geste À toi')
        elif status == 'running':
            confirme = False
            dernier = None
            if run and run.get('status') == 'running' and _pid_vivant(run.get('worker_pid')):
                dernier = run.get('last_heartbeat_at') or run.get('started_at')
                frais = bool(dernier and (now - float(dernier)) <= SEUIL_ACTIVITE_S)
                metier = any(e.get('run_id') in (None, run.get('id')) for e in evts_business.get(tid, []))
                confirme = bool(frais and metier)
            zone = 'production'
            qualifier = 'activité confirmée' if confirme else 'activité non confirmée'
        elif status in ('ready', 'todo'):
            if deps_ouvertes:
                zone, qualifier = 'reporte', 'dépendance non satisfaite'
                raison = '%d dépendance(s) ouverte(s)' % len(deps_ouvertes)
            else:
                zone, qualifier = 'reception', 'prête à être prise'
        elif status == 'triage':
            if lot:
                zone, qualifier = 'atoi', 'à qualifier · %s' % lot['categorie']
                badges.append('lot à toi')
            else:
                zone, qualifier = 'reception', 'à qualifier (triage)'
        elif status == 'review':
            if lot:
                zone, qualifier = 'atoi', 'contrôle · %s' % lot['categorie']
                badges.append('lot à toi')
            else:
                zone, qualifier = 'production', 'contrôle demandé (activité non confirmée)'
        elif status == 'blocked':
            if lot:
                zone, qualifier = 'atoi', 'décision · %s' % lot['categorie']
                raison = 'lot ouvert dans À toi : la question vit dans À toi, jamais ici'
                badges.append('lot à toi')
            elif kind == 'needs_input':
                zone, qualifier = 'reporte', 'attente de décision sans lot ouvert'
                raison = 'blocked/needs_input sans lot répondable dans À toi : à contrôler'
                a_controler = True
            elif t.get('last_failure_error') or (t.get('consecutive_failures') or 0) > 0:
                zone, qualifier = 'reporte', 'échec'
                raison = expurger(t.get('last_failure_error') or 'échec du worker', 140)
            else:
                zone, qualifier = 'reporte', 'raison technique (%s)' % (kind or 'non précisée')
                raison = 'blocage technique déclaré par le worker ; reprise possible par la carte'
        elif status == 'scheduled':
            zone, qualifier = 'reporte', 'reprise programmée'
        else:
            zone, qualifier = 'exception', 'statut %s non traité' % status
            a_controler = True

        tentative = None
        if run:
            debut = run.get('started_at')
            dernier = run.get('last_heartbeat_at') or debut
            tentative = {
                'run': run.get('id'),
                'debut': _iso(debut),
                'dernier_signal': _iso(dernier),
                'duree_s': int(max(0, now - float(debut))) if debut else None,
                'worker_pid': run.get('worker_pid'),
                'worker_vivant': _pid_vivant(run.get('worker_pid')) if run.get('status') == 'running' else False,
                'activite_confirmee': bool(zone == 'production' and qualifier == 'activité confirmée'),
                'profil': run.get('profile'),
            }
        carte = {
            'key': self.board + '/' + tid,
            'board': self.board,
            'id': tid,
            'titre': expurger(t.get('title'), 200),
            'raw': {
                'status': status,
                'block_kind': kind,
                'scheduled_until': _iso(t.get('scheduled_until')),
                'current_run_id': t.get('current_run_id'),
                'consecutive_failures': t.get('consecutive_failures') or 0,
                'created_at': _iso(t.get('created_at')),
                'completed_at': _iso(t.get('completed_at')),
            },
            'scope': {'tenant': t.get('tenant'), 'responsable': t.get('assignee'),
                      'cree_par': t.get('created_by')},
            'zone': zone,
            'zone_label': ZONE_LABEL[zone],
            'qualifier': qualifier,
            'raison': raison,
            'badges': badges,
            'a_controler': a_controler,
            'lot': ({'ouvert': True, 'categorie': lot['categorie'], 'origine': lot['origine'],
                     'items': lot['items'], 'repondus': lot['repondus']}
                    if lot else None),
            'echeance': _iso(t.get('scheduled_until')) if status == 'scheduled' else None,
            'dependances_ouvertes': len(deps_ouvertes),
            'priorite': (priorites or {}).get(tid) or 0,
            'tentative': tentative,
            'agent': {'profil': t.get('assignee'), 'modele_demande': t.get('model_override'),
                      'fournisseur_demande': t.get('provider_override'), 'modele_observe': None,
                      'modele_effectif': modele_effectif[0], 'modele_libelle': _modeles.libelle(modele_effectif[0]),
                      'fournisseur_effectif': modele_effectif[1], 'modele_source': modele_effectif[2]},
            'plan': plans.get(tid) if status == 'running' else None,
            'preuves': int(preuves.get(tid) or 0),
            'resultat': ({'present': True, 'resume': expurger(t.get('result')), 'verifie': bool(completes is None or tid in completes)}
                         if (t.get('result') or '').strip() else {'present': False, 'resume': '', 'verifie': bool(completes is None or tid in completes)}),
            'journal': [{'kind': e['kind'], 'at': _iso(e['created_at'])} for e in evenements[-6:]],
            '_completed_at': float(t.get('completed_at') or 0),
            '_id': tid,
        }
        return carte

    # -- rafraîchissement -----------------------------------------------------------------------
    def rafraichir(self, now=None, ttl=3.0):  # ttl=0 : relit la source tout de suite
        now = now or time.time()
        if self.generation and (now - self.construit) < ttl:
            return self.generation
        cartes, max_event, temps = self._lire(now)
        empreinte = hashlib.sha1(json.dumps(
            [[c['key'], c['raw']['status'], c['raw']['block_kind'], c['raw']['current_run_id'],
              c['raw']['scheduled_until'], c['raw']['completed_at'], c['zone'], c['qualifier'],
              (c['tentative'] or {}).get('activite_confirmee'), c['resultat']['verifie'],
              c['preuves'], len(c['journal'])] for c in sorted(cartes.values(), key=lambda x: x['key'])],
            ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()[:12]
        gen = 'g' + empreinte
        self.max_event_id = max_event
        self.temps_snapshot = temps
        if gen in self.generations:
            # Le tri paginé est stable, les signaux et le curseur restent vivants.
            self.generations[gen] = dict(self.generations[gen], cartes=cartes, max_event_id=max_event, temps=temps)
        else:
            closes = sorted(((c['_completed_at'], c['id'], k) for k, c in cartes.items()
                             if c['raw']['status'] in ('done', 'archived')), key=lambda x: (x[0], x[1]), reverse=True)
            self.generations[gen] = {'cartes': cartes, 'closes': closes, 'max_event_id': max_event,
                                     'temps': temps}
            if len(self.generations) > MAX_GENERATIONS:
                for vieux in list(self.generations)[:-MAX_GENERATIONS]:
                    self.generations.pop(vieux, None)
        self.generation = gen
        self.construit = now
        self.lectures += 1
        return gen

    def etat(self, gen=None):
        if gen is None:
            gen = self.rafraichir()
        if gen not in self.generations:
            raise AtelierError('generation inconnue ou hors rétention : reprendre le snapshot')
        return gen, self.generations[gen]


# -- API de lecture ------------------------------------------------------------------------------
def _public(carte):
    return {k: v for k, v in carte.items() if not k.startswith('_')}


def _compteurs(cartes):
    zones = {z: 0 for z in ZONES}
    bruts = {}
    sous = {'reporte': {}, 'termine': {}, 'production': {'confirmee': 0, 'non_confirmee': 0},
            'exception': {}, 'atoi': {}}
    for c in cartes:
        zones[c['zone']] += 1
        bruts[c['raw']['status']] = bruts.get(c['raw']['status'], 0) + 1
        if c['zone'] == 'reporte':
            cle = c['qualifier'].split(' (')[0]
            sous['reporte'][cle] = sous['reporte'].get(cle, 0) + 1
        elif c['zone'] == 'termine':
            cle = 'geste en attente dans À toi' if c['lot'] else 'livré'
            sous['termine'][cle] = sous['termine'].get(cle, 0) + 1
        elif c['zone'] == 'production':
            sous['production']['confirmee' if c['qualifier'] == 'activité confirmée' else 'non_confirmee'] += 1
        elif c['zone'] == 'exception':
            sous['exception'][c['qualifier']] = sous['exception'].get(c['qualifier'], 0) + 1
        elif c['zone'] == 'atoi':
            cle = c['lot']['categorie'] if c['lot'] else 'sans lot'
            sous['atoi'][cle] = sous['atoi'].get(cle, 0) + 1
    return {'zones': zones, 'bruts': dict(sorted(bruts.items())), 'sous': sous,
            'total': sum(zones.values()), 'a_controler': sum(1 for c in cartes if c['a_controler'])}


def _filtrer(cartes, tenant, responsable):
    out = []
    for c in cartes:
        if tenant and c['scope']['tenant'] != tenant:
            continue
        if responsable and c['scope']['responsable'] != responsable:
            continue
        out.append(c)
    return out


def snapshot(registre, tenant=None, responsable=None, now=None, frais=False):
    """Snapshot : toutes les cartes ouvertes (hors done/archived) + compteurs + curseurs."""
    gen = registre.rafraichir(now, ttl=0.0 if frais else 3.0)
    _, etat = registre.etat(gen)
    cartes = list(etat['cartes'].values())
    compteurs_board = _compteurs(cartes)
    portee = _filtrer(cartes, tenant, responsable)
    compteurs_portee = _compteurs(portee)
    # Les closes (done/archived) ne sont jamais dans le snapshot : elles se paginent par
    # /api/atelier/closes (ordre completed_at, id). Une carte done en Exception reste une close.
    ouvertes = sorted([c for c in portee if c['raw']['status'] not in ('done', 'archived')
                       and c['zone'] not in ('termine', 'archive')],
                      key=lambda c: (_ORDRE.get(c['zone'], 9), c['key']))
    valeurs_tenant = {}
    valeurs_resp = {}
    for c in cartes:
        t = c['scope']['tenant'] or '(aucun)'
        valeurs_tenant[t] = valeurs_tenant.get(t, 0) + 1
        r = c['scope']['responsable'] or '(aucun)'
        valeurs_resp[r] = valeurs_resp.get(r, 0) + 1
    return {
        'ok': True,
        'banc': 'atelier-porte3',
        'lecture_seule': True,
        'board': registre.board,
        'portee': {'board': registre.board, 'tenant': tenant or None, 'responsable': responsable or None},
        'generation': gen,
        'temps_serveur': _iso(now or time.time()),
        'curseurs': {
            'board': registre.board,
            'max_event_id': etat['max_event_id'],
            'closes_ordre': 'completed_at desc, id desc',
            'closes_total': len(etat['closes']),
            'closes_premier': None,
            'closes_apres': None,
        },
        'completude': {
            'transaction_unique': True,
            'hors_statut_connu': sum(1 for c in cartes if c['raw']['status'] not in STATUTS_CONNUS),
            'total_board': len(cartes),
            'dans_portee': len(portee),
            'hors_filtre': len(cartes) - len(portee),
            'filtres_actifs': {'tenant': tenant or None, 'responsable': responsable or None},
        },
        'compteurs': compteurs_board,
        'compteurs_portee': compteurs_portee,
        'filtres_disponibles': {
            'boards': list(BOARDS),
            'tenants': dict(sorted(valeurs_tenant.items(), key=lambda x: -x[1])),
            'responsables': dict(sorted(valeurs_resp.items(), key=lambda x: -x[1])),
        },
        'cartes_ouvertes': [_public(c) for c in ouvertes],
        'explication': {
            'zones': 'Réception=ready/todo/triage sans dépendance ; Production=running ou review à contrôler ; '
                     'À toi=lot ouvert dans À toi (blocked/triage/review) ; Reporté=scheduled, dépendance, '
                     'verrou de sécurité, arrêt humain, échec, raison technique ; Terminé=done avec résultat ; '
                     'Exception=statut inconnu ou done sans résultat ; Archive=archived, listée à part.',
            'filtre': 'Aucun filtre par défaut : le board entier est compté. Un filtre actif indique toujours '
                      'le nombre de cartes hors filtre.',
        },
    }


_ORDRE = {'atoi': 0, 'production': 1, 'reception': 2, 'reporte': 3, 'exception': 4, 'termine': 5, 'archive': 6}


def closes(registre, generation=None, statut='tous', apres=None, limite=100, tenant=None, responsable=None,
           zone=None, now=None):
    """Pagination des closes (done/archived) par (completed_at, id) décroissant, sur une génération."""
    if generation is None:
        generation = registre.rafraichir(now)
    elif generation not in registre.generations:
        registre.rafraichir(now)
        raise AtelierError('generation inconnue ou hors rétention : reprendre le snapshot')
    gen, etat = registre.etat(generation)
    try:
        limite = int(limite)
    except (TypeError, ValueError):
        raise AtelierError('limite invalide')
    limite = max(1, min(limite, 500))
    if statut not in ('tous', 'done', 'archived'):
        raise AtelierError('statut de pagination invalide')
    if zone is not None and zone not in ZONES:
        raise AtelierError('zone de pagination invalide')
    liste = etat['closes']
    position = None
    if apres:
        d = _detoken(apres)
        if d.get('g') != gen:
            raise AtelierError('génération du curseur différente de la génération servie : reprendre le snapshot')
        c = d.get('c') or [None]
        cle = c[0]
        idx = next((i for i, e in enumerate(liste) if e[2] == cle), None)
        if idx is None:
            raise AtelierError('curseur de pagination inconnu : reprendre le snapshot')
        position = idx + 1
    debut = position or 0
    retenues = []
    i = debut
    while i < len(liste) and len(retenues) < limite:
        c = etat['cartes'][liste[i][2]]
        if statut == 'tous' or c['raw']['status'] == statut:
            if zone and c['zone'] != zone:
                pass
            elif (not tenant or c['scope']['tenant'] == tenant) and (not responsable or c['scope']['responsable'] == responsable):
                retenues.append(c)
        i += 1
    dernier = liste[i - 1][2] if i > debut else None
    suivant = (_token({'g': gen, 'c': [dernier]}) if dernier and i < len(liste) else None)
    return {
        'ok': True, 'board': registre.board, 'generation': gen, 'statut': statut,
        'cartes': [_public(c) for c in retenues],
        'lus': i, 'total_closes': len(liste), 'suivant': suivant,
        'compteur_filtre': sum(1 for e in liste if (statut == 'tous' or etat['cartes'][e[2]]['raw']['status'] == statut)
                               and (not zone or etat['cartes'][e[2]]['zone'] == zone)),
        'filtre': {'tenant': tenant or None, 'responsable': responsable or None, 'zone': zone or None},
    }


def compteurs_source(cfg, board):
    """Lecture directe de la source SQLite (contrôle porte 3) : clés et statuts bruts."""
    con = _ro(cfg.board_path(board))
    try:
        con.execute('begin')
        cles = {}
        for r in con.execute('select id,status,block_kind,tenant,assignee from tasks'):
            cles[board + '/' + r['id']] = {'status': r['status'], 'block_kind': r['block_kind'],
                                           'tenant': r['tenant'], 'assignee': r['assignee']}
        max_event = con.execute('select coalesce(max(id),0) m from task_events').fetchone()['m']
        con.execute('rollback')
    finally:
        con.close()
    return cles, max_event


def registre(cfg, board):
    return Registre(cfg, board)
