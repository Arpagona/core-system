"""Espace privé Téléphone — propositions de rappel et d'organisation envoyées par le téléphone de Thibaud.

Principes vérifiés par les tests de `tests/test_telephone.py` :
- le serveur ne reçoit QUE des champs structurés courts (source, genre, résumé <= 140 caractères, date, zone choisie,
  contact, clé d'idempotence) : aucun texte brut de message, aucun numéro, aucun code, aucune coordonnée ;
- chaque source (partage SMS / WhatsApp, appels manqués, lieux) a son consentement distinct, révocable ;
- rien n'est créé sans décision : un événement devient une *proposition*, jamais un rappel d'office ;
- aucune interprétation par un modèle : ce module n'appelle ni Hermes, ni Telegram, ni le réseau ;
- rétention minimale : les éléments plus vieux que la rétention (défaut 7 jours) sont effacés à chaque lecture/écriture ;
- contenu traité comme donnée non fiable : bornes, caractères contrôlés refusés, échappement côté navigateur.
"""
import hashlib
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

SOURCES = ('partage', 'appel', 'lieu', 'notification')
GENRES = ('rdv', 'rappel', 'appel_manque', 'lieu', 'autre')
GENRES_PAR_SOURCE = {'partage': ('rdv', 'rappel', 'autre'), 'appel': ('appel_manque',), 'lieu': ('lieu',),
                     'notification': ('rdv', 'rappel', 'autre')}
CHAMPS = ('appareil', 'source', 'genre', 'resume', 'quand', 'zone', 'contact', 'cle')
CONSENTEMENTS = ('partage', 'appels', 'lieux', 'pause', 'reponse', 'notification', 'retention_jours')
CLES_CONSENTEMENT = {'partage': 'partage', 'appel': 'appels', 'lieu': 'lieux', 'notification': 'notification'}
RETENTION_DEFAUT = 7
RETENTION_MIN, RETENTION_MAX = 1, 30
MAX_PROPOSITIONS = 300
MAX_RESUME = 140
MAX_TEXTES_LIBRES = 60


class TelError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _net(v):
    """Texte court : espaces normalisés, caractères de contrôle refusés."""
    if not isinstance(v, str):
        raise TelError(400, 'Texte attendu')
    if any(ord(c) < 32 or ord(c) == 127 for c in v):
        raise TelError(400, 'Caractère de contrôle refusé')
    return ' '.join(v.split())


def _resume(v):
    t = _net(v)
    if not t:
        raise TelError(400, 'Résumé vide')
    if len(t) > MAX_RESUME:
        raise TelError(400, 'Résumé trop long (140 caractères) : envoyer un extrait, jamais le message')
    if re.search(r'\d{6,}', t):
        raise TelError(400, 'Suite de chiffres refusée : aucun numéro, aucun code ne sort du téléphone')
    if '://' in t or '@' in t or '<' in t or '>' in t:
        raise TelError(400, 'Lien, adresse ou balise refusé dans un résumé')
    return t


def _contact(v):
    t = _net(v)
    if not t:
        return ''
    if len(t) > 40 or not re.fullmatch(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ .'\-]{0,39}", t):
        raise TelError(400, 'Contact invalide (nom seul, sans chiffre)')
    return t


def _zone(v):
    t = _net(v)
    if not t:
        return ''
    if len(t) > 30 or not re.fullmatch(r"[A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9 .'\-_]{0,29}", t):
        raise TelError(400, 'Zone invalide (nom choisi, sans coordonnée)')
    if not re.search(r'[A-Za-zÀ-ÿ]', t):
        raise TelError(400, 'Zone invalide (nom choisi, sans coordonnée)')
    return t


def _quand(v):
    t = _net(v)
    if not t:
        return ''
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?', t):
        raise TelError(400, 'Date invalide (AAAA-MM-JJ ou AAAA-MM-JJTHH:MM)')
    try:
        datetime.strptime(t, '%Y-%m-%dT%H:%M' if 'T' in t else '%Y-%m-%d')
    except ValueError:
        raise TelError(400, 'Date inexistante')
    return t


def _appareil(v):
    t = v.strip().lower() if isinstance(v, str) else ''
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{7,39}', t):
        raise TelError(400, 'Identifiant d’appareil invalide')
    return t


def _masquer(ts, maintenant):
    """Horodatage lisible sans exposer de détail (heure locale courte)."""
    if not ts:
        return ''
    return time.strftime('%Y-%m-%d %H:%M', time.localtime(ts))


class Telephone:
    """Stockage privé du téléphone : propositions, rappels, lieux choisis, consentements, appareils."""

    def __init__(self, data_dir, clock=time.time, retention=RETENTION_DEFAUT, generateur=None):
        self.dossier = Path(data_dir) / 'telephone'
        self.fichier = self.dossier / 'telephone.json'
        self.clock = clock
        self.retention = max(RETENTION_MIN, min(RETENTION_MAX, int(retention)))
        self.generateur = generateur   # None = réponses assistées indisponibles (aucun moteur branché)

    # -- stockage ----------------------------------------------------------------------------------------------------
    def _vide(self):
        return {'version': 1, 'appareils': {}, 'propositions': [], 'rappels': [], 'lieux': [], 'journal': []}

    def _charger(self):
        try:
            d = json.loads(self.fichier.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            d = self._vide()
        if not isinstance(d, dict) or d.get('version') != 1:
            d = self._vide()
        for k, v in self._vide().items():
            d.setdefault(k, v)
        return d

    def _sauver(self, d):
        self.dossier.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.dossier, 0o700)
        except OSError:
            pass
        tmp = self.fichier.with_suffix('.tmp')
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding='utf-8')
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.fichier)

    def _journal(self, d, quoi):
        d['journal'].insert(0, {'ts': int(self.clock()), 'quoi': quoi[:80]})
        del d['journal'][MAX_TEXTES_LIBRES:]

    # -- rétention et révocation -------------------------------------------------------------------------------------
    def _purge(self, d):
        """Efface ce qui dépasse la rétention de chaque appareil (défaut : rétention du module) et les restes d'un appareil révoqué."""
        t = self.clock()
        revoques = {a for a, v in d['appareils'].items() if v.get('revoque')}

        def limite(appareil):
            c = (d['appareils'].get(appareil) or {}).get('consentement') or {}
            r = c.get('retention_jours')
            if isinstance(r, int) and RETENTION_MIN <= r <= RETENTION_MAX:
                return r * 86400
            return self.retention * 86400

        avant = (len(d['propositions']), len(d['rappels']), len(d['lieux']))
        d['propositions'] = [p for p in d['propositions']
                             if p.get('appareil') not in revoques and t - p.get('recu', 0) <= limite(p.get('appareil'))]
        d['lieux'] = [l for l in d['lieux'] if l.get('appareil') not in revoques and t - l.get('vu', 0) <= limite(l.get('appareil'))]
        d['rappels'] = [r for r in d['rappels'] if r.get('etat') != 'supprime' and t - r.get('cree', 0) <= limite(r.get('appareil'))]
        # journal et appareils muets : on garde l'appareil (pour refuser proprement), jamais de trace au-delà de 90 jours
        d['appareils'] = {a: v for a, v in d['appareils'].items() if v.get('revoque') or t - v.get('vu', 0) <= 90 * 86400}
        del d['journal'][MAX_TEXTES_LIBRES:]
        return avant != (len(d['propositions']), len(d['rappels']), len(d['lieux']))

    # -- consentements ------------------------------------------------------------------------------------------------
    def consentement(self, corps):
        if not isinstance(corps, dict) or set(corps) - set(CONSENTEMENTS) - {'appareil'}:
            raise TelError(400, 'Champs inconnus dans le consentement')
        appareil = _appareil(corps.get('appareil'))
        d = self._charger()
        a = d['appareils'].setdefault(appareil, {'cree': int(self.clock()), 'vu': 0, 'revoque': False})
        if a.get('revoque'):
            raise TelError(403, 'Appareil révoqué : consentement refusé')
        c = {}
        for k in ('partage', 'appels', 'lieux', 'pause'):
            v = corps.get(k)
            if not isinstance(v, bool):
                raise TelError(400, 'Consentement booléen attendu : ' + k)
            c[k] = v
        rep = corps.get('reponse', False)   # consentement distinct : réponses assistées (désactivé par défaut)
        if not isinstance(rep, bool):
            raise TelError(400, 'Consentement booléen attendu : reponse')
        c['reponse'] = rep
        notif = corps.get('notification', False)   # consentement distinct : nouvelles notifications SMS/WhatsApp (désactivé par défaut)
        if not isinstance(notif, bool):
            raise TelError(400, 'Consentement booléen attendu : notification')
        c['notification'] = notif
        r = corps.get('retention_jours')
        if not isinstance(r, int) or not RETENTION_MIN <= r <= RETENTION_MAX:
            raise TelError(400, 'Rétention attendue entre 1 et 30 jours')
        c['retention_jours'] = r
        c['maj'] = int(self.clock())
        a['consentement'] = c
        a['vu'] = int(self.clock())
        self._journal(d, 'consentement partage=%s appels=%s lieux=%s pause=%s notif=%s ret=%s' % (
            c['partage'], c['appels'], c['lieux'], c['pause'], c['notification'], c['retention_jours']))
        self._purge(d)
        self._sauver(d)
        return {'ok': True, 'appareil': self._appareil_vu(appareil, a)}

    def _appareil_vu(self, appareil, a):
        c = a.get('consentement') or {}
        return {'id': appareil[:8], 'vu': _masquer(a.get('vu'), 0), 'revoque': bool(a.get('revoque')),
                'partage': bool(c.get('partage')), 'appels': bool(c.get('appels')), 'lieux': bool(c.get('lieux')),
                'pause': bool(c.get('pause')), 'reponse': bool(c.get('reponse')), 'notification': bool(c.get('notification')),
                'retention_jours': c.get('retention_jours', self.retention),
                'maj': _masquer(c.get('maj'), 0)}

    def revoquer(self, corps):
        """Révocation depuis le téléphone ou l'espace privé : consentements coupés et données de l'appareil effacées."""
        appareil = _appareil((corps or {}).get('appareil'))
        d = self._charger()
        a = d['appareils'].get(appareil)
        if not a:
            raise TelError(404, 'Appareil inconnu')
        a['revoque'] = True
        a['vu'] = int(self.clock())
        a.setdefault('consentement', {}).update({'partage': False, 'appels': False, 'lieux': False, 'pause': True, 'reponse': False, 'notification': False, 'maj': int(self.clock())})
        self._journal(d, 'révocation appareil %s' % appareil[:8])
        self._purge(d)
        self._sauver(d)
        return {'ok': True, 'supprime': True}

    # -- événements (jamais de texte brut) ----------------------------------------------------------------------------
    def evenement(self, corps):
        if not isinstance(corps, dict):
            raise TelError(400, 'Objet attendu')
        interdits = [k for k in corps if k not in CHAMPS]
        if interdits:
            raise TelError(400, 'Champ interdit : ' + ', '.join(sorted(interdits))[:60])
        appareil = _appareil(corps.get('appareil'))
        source = corps.get('source')
        if source not in SOURCES:
            raise TelError(400, 'Source inconnue')
        genre = corps.get('genre')
        if genre not in GENRES:
            raise TelError(400, 'Genre inconnu')
        if genre not in GENRES_PAR_SOURCE[source]:
            raise TelError(400, 'Genre incompatible avec la source')
        resume = _resume(corps.get('resume', ''))
        quand = _quand(corps.get('quand', ''))
        zone = _zone(corps.get('zone', ''))
        contact = _contact(corps.get('contact', ''))
        cle = corps.get('cle', '')
        if not isinstance(cle, str) or not re.fullmatch(r'[a-f0-9]{16,64}', cle):
            raise TelError(400, 'Clé d’idempotence invalide (16 à 64 hexadécimaux)')
        if source == 'lieu' and not zone:
            raise TelError(400, 'Zone requise pour un événement de lieu')

        d = self._charger()
        a = d['appareils'].get(appareil)
        if not a:
            raise TelError(403, 'Appareil non consenti : enregistrer le consentement d’abord')
        if a.get('revoque'):
            raise TelError(403, 'Appareil révoqué')
        c = a.get('consentement') or {}
        cle_consentement = CLES_CONSENTEMENT[source]
        if c.get('pause'):
            raise TelError(409, 'Pause demandée sur le téléphone : rien n’est accepté')
        if not c.get(cle_consentement):
            raise TelError(403, 'Source non consentie sur ce téléphone : ' + source)
        a['vu'] = int(self.clock())

        pid = 'p_' + hashlib.sha256((appareil + '|' + cle).encode()).hexdigest()[:12]
        deja = next((p for p in d['propositions'] if p['id'] == pid), None)
        if deja:
            self._journal(d, 'doublon ignoré %s' % deja['id'])
            self._purge(d)
            self._sauver(d)
            return {'ok': True, 'id': deja['id'], 'doublon': True, 'afficher': []}

        if source == 'lieu':   # contexte de lieu : dernier passage par zone, jamais de trajet
            d['lieux'] = [l for l in d['lieux'] if not (l.get('zone') == zone and l.get('appareil') == appareil)]
            d['lieux'].insert(0, {'zone': zone, 'appareil': appareil, 'vu': int(self.clock()), 'appareil_vu': appareil[:8]})
            a_afficher = []
            for r in d['rappels']:
                if r.get('etat') == 'actif' and not r.get('quand') and r.get('zone') == zone:
                    r['propose_le'] = int(self.clock())
                    a_afficher.append({'id': r['id'], 'resume': r['resume'], 'zone': zone})
            self._journal(d, 'lieu %s' % zone[:24])
            self._purge(d)
            self._sauver(d)
            return {'ok': True, 'id': '', 'doublon': False, 'afficher': a_afficher}

        d['propositions'].insert(0, {'id': pid, 'appareil': appareil, 'source': source, 'genre': genre, 'resume': resume,
                                     'quand': quand, 'zone': zone, 'contact': contact, 'recu': int(self.clock()),
                                     'etat': 'a_decider', 'cle': cle})
        del d['propositions'][MAX_PROPOSITIONS:]
        self._journal(d, 'proposition %s (%s/%s)' % (pid, source, genre))
        self._purge(d)
        self._sauver(d)
        return {'ok': True, 'id': pid, 'doublon': False, 'afficher': []}

    # -- décisions de Thibaud dans l'espace privé ---------------------------------------------------------------------
    def action(self, corps):
        pid = (corps or {}).get('id')
        quoi = (corps or {}).get('action')
        if quoi not in ('accepter', 'ignorer', 'supprimer'):
            raise TelError(400, 'Action inconnue')
        d = self._charger()
        p = next((x for x in d['propositions'] if x['id'] == pid), None)
        if not p:
            raise TelError(404, 'Proposition introuvable')
        if quoi == 'supprimer':
            d['propositions'] = [x for x in d['propositions'] if x['id'] != pid]
            self._journal(d, 'proposition supprimée %s' % pid)
        elif quoi == 'ignorer':
            p['etat'] = 'ignoree'
            self._journal(d, 'proposition ignorée %s' % pid)
        else:
            if p['etat'] == 'acceptee':
                return {'ok': True, 'id': p.get('rappel', ''), 'deja': True}
            p['etat'] = 'acceptee'
            rid = 'r_' + hashlib.sha256((pid + '|' + str(int(self.clock()))).encode()).hexdigest()[:12]
            p['rappel'] = rid
            d['rappels'].insert(0, {'id': rid, 'resume': p['resume'], 'quand': p['quand'], 'zone': p['zone'],
                                    'contact': p['contact'], 'source': p['source'], 'cree': int(self.clock()),
                                    'propose': int(self.clock()), 'etat': 'actif', 'notifie_le': 0, 'appareil': p['appareil']})
            self._journal(d, 'rappel créé %s' % rid)
        self._purge(d)
        self._sauver(d)
        return {'ok': True}

    def rappel(self, corps):
        """Rappel saisi dans l'espace privé (sans passer par le téléphone)."""
        if not isinstance(corps, dict) or set(corps) - {'resume', 'quand', 'zone'}:
            raise TelError(400, 'Champs inconnus')
        resume = _resume(corps.get('resume', ''))
        quand = _quand(corps.get('quand', ''))
        zone = _zone(corps.get('zone', ''))
        if not quand and not zone:
            raise TelError(400, 'Une date ou une zone est nécessaire')
        d = self._charger()
        rid = 'r_' + hashlib.sha256((resume + '|' + str(int(self.clock()))).encode()).hexdigest()[:12]
        d['rappels'].insert(0, {'id': rid, 'resume': resume, 'quand': quand, 'zone': zone, 'contact': '', 'source': 'prive',
                                'cree': int(self.clock()), 'propose': int(self.clock()), 'etat': 'actif',
                                'notifie_le': 0, 'appareil': ''})
        self._journal(d, 'rappel privé créé %s' % rid)
        self._purge(d)
        self._sauver(d)
        return {'ok': True, 'id': rid}

    def rappel_etat(self, corps):
        rid = (corps or {}).get('id')
        etat = (corps or {}).get('etat')
        if etat not in ('fait', 'supprimer', 'actif'):
            raise TelError(400, 'État inconnu')
        d = self._charger()
        r = next((x for x in d['rappels'] if x['id'] == rid), None)
        if not r:
            raise TelError(404, 'Rappel introuvable')
        if etat == 'supprimer':
            d['rappels'] = [x for x in d['rappels'] if x['id'] != rid]
        else:
            r['etat'] = etat
            if etat == 'actif':
                r['notifie_le'] = 0
        self._journal(d, 'rappel %s -> %s' % (rid, etat))
        self._purge(d)
        self._sauver(d)
        return {'ok': True}

    def purger_tout(self, corps=None):
        """Suppression complète, depuis l'espace privé ou depuis le téléphone (l'appareil reste connu pour refuser proprement)."""
        appareil = ''
        if isinstance(corps, dict) and corps.get('appareil'):
            appareil = _appareil(corps.get('appareil'))
        d = self._charger()
        if appareil:
            d['propositions'] = [p for p in d['propositions'] if p.get('appareil') != appareil]
            d['lieux'] = [l for l in d['lieux'] if l.get('appareil') != appareil]
            d['rappels'] = [r for r in d['rappels'] if r.get('appareil') != appareil]
        else:
            d['propositions'], d['rappels'], d['lieux'] = [], [], []
            for a in d['appareils'].values():
                a['consentement'] = {'partage': False, 'appels': False, 'lieux': False, 'pause': True, 'reponse': False, 'notification': False, 'retention_jours': self.retention, 'maj': int(self.clock())}
        self._journal(d, 'suppression complète' + (' appareil ' + appareil[:8] if appareil else ''))
        self._sauver(d)
        return {'ok': True}

    # -- réponses SMS / WhatsApp assistées par GONA (demande explicite de Thibaud, 31/12/2026) --------------------------
    def reponse(self, corps):
        """Rédige jusqu'à trois brouillons de réponse à partir d'un message que Thibaud vient de partager.
        Exception explicite et demandée : le message est transmis au moteur GONA (son propre serveur) le temps de la
        rédaction ; il n'est NI stocké NI journalisé ici. Consentement distinct `reponse`, refusé sinon."""
        if not isinstance(corps, dict) or set(corps) - {'appareil', 'message', 'canal', 'intention'}:
            raise TelError(400, 'Champs inconnus dans la demande de réponse')
        appareil = _appareil(corps.get('appareil'))
        canal = corps.get('canal')
        if canal not in ('sms', 'whatsapp'):
            raise TelError(400, 'Canal attendu : sms ou whatsapp')
        message = corps.get('message')
        if not isinstance(message, str) or not message.strip():
            raise TelError(400, 'Message vide')
        if len(message) > 1200:
            raise TelError(400, 'Message trop long pour une réponse assistée (1200 caractères)')
        intention = _net(corps.get('intention', '') or '')
        if len(intention) > 60:
            raise TelError(400, 'Intention trop longue (60 caractères)')
        d = self._charger()
        a = d['appareils'].get(appareil)
        if not a or a.get('revoque'):
            raise TelError(403, 'Appareil inconnu ou révoqué')
        c = a.get('consentement') or {}
        if c.get('pause'):
            raise TelError(409, 'Pause demandée sur le téléphone')
        if not c.get('reponse'):
            raise TelError(403, 'Réponse assistée non consentie sur ce téléphone')
        if self.generateur is None:
            raise TelError(503, 'Réponse assistée indisponible sur cette installation')
        a['vu'] = int(self.clock())
        try:
            brut = self.generateur(message, canal, intention)
        except Exception:
            self._journal(d, 'réponse assistée : moteur indisponible')
            self._sauver(d)
            raise TelError(503, 'GONA n’a pas répondu à temps : réessaie dans un instant')
        brouillons = []
        for b in (brut if isinstance(brut, (list, tuple)) else str(brut).split('\n')):
            t = ' '.join(str(b).split())
            if len(t) < 4:
                continue
            brouillons.append(t[:240])
            if len(brouillons) == 3:
                break
        if not brouillons:
            raise TelError(502, 'Aucun brouillon exploitable')
        self._journal(d, 'réponse assistée proposée (%s, %d brouillons)' % (canal, len(brouillons)))
        self._purge(d)
        self._sauver(d)   # le message reçu n'est jamais écrit : seul un compteur de journal reste
        return {'ok': True, 'brouillons': brouillons}

    # -- côté téléphone -----------------------------------------------------------------------------------------------
    def a_notifier(self, appareil):
        """Rappels actifs datés à afficher sur le téléphone (une seule fois chacun)."""
        appareil = _appareil(appareil)
        d = self._charger()
        a = d['appareils'].get(appareil)
        if not a or a.get('revoque'):
            raise TelError(403, 'Appareil inconnu ou révoqué')
        maintenant = time.strftime('%Y-%m-%dT%H:%M', time.localtime(self.clock()))
        out = []
        for r in d['rappels']:
            if r.get('etat') != 'actif' or not r.get('quand') or r.get('notifie_le'):
                continue
            if r.get('appareil') not in ('', appareil):
                continue
            if r['quand'][:16] <= maintenant[:16]:
                out.append({'id': r['id'], 'resume': r['resume'], 'quand': r['quand'], 'zone': r['zone']})
        return {'ok': True, 'rappels': out}

    def notifie(self, corps):
        rid = (corps or {}).get('id')
        d = self._charger()
        r = next((x for x in d['rappels'] if x['id'] == rid), None)
        if not r:
            raise TelError(404, 'Rappel introuvable')
        r['notifie_le'] = int(self.clock())
        self._sauver(d)
        return {'ok': True}

    # -- vue de l'espace privé ----------------------------------------------------------------------------------------
    def etat(self):
        d = self._charger()
        if self._purge(d):
            self._sauver(d)
        appareils = [dict(self._appareil_vu(a, v)) for a, v in sorted(d['appareils'].items(), key=lambda kv: -kv[1].get('vu', 0))][:10]
        props = []
        for p in d['propositions']:
            if p.get('etat') not in ('a_decider', 'acceptee'):
                continue
            props.append({'id': p['id'], 'source': p['source'], 'genre': p['genre'], 'resume': p['resume'], 'quand': p['quand'],
                          'zone': p['zone'], 'contact': p['contact'], 'recu': _masquer(p.get('recu'), 0), 'etat': p['etat'],
                          'appareil': p.get('appareil', '')[:8], 'rappel': p.get('rappel', '')})
        rappels = []
        for r in d['rappels']:
            if r.get('etat') not in ('actif', 'fait'):
                continue
            rappels.append({'id': r['id'], 'resume': r['resume'], 'quand': r.get('quand', ''), 'zone': r.get('zone', ''),
                            'contact': r.get('contact', ''), 'source': r.get('source', ''), 'etat': r['etat'],
                            'cree': _masquer(r.get('cree'), 0), 'notifie': _masquer(r.get('notifie_le'), 0)})
        lieux = [{'zone': l['zone'], 'vu': _masquer(l.get('vu'), 0)} for l in d['lieux'][:20]]
        return {'actif': True, 'retention_jours': self.retention, 'appareils': appareils, 'propositions': props,
                'rappels': rappels, 'lieux': lieux, 'journal': d['journal'][:20],
                'compteurs': {'propositions_a_decider': sum(1 for p in props if p['etat'] == 'a_decider'),
                              'rappels_actifs': sum(1 for r in rappels if r['etat'] == 'actif'),
                              'appareils': len(appareils), 'lieux': len(lieux)},
                'maj': _masquer(self.clock(), 0)}
