"""À toi — seul endroit où Thibaud est sollicité (règle 24/12/2026 : « les questions c’est uniquement dans mon atoi »).

Une attente humaine — carte Kanban `blocked`/`triage` + `needs_input`, ou question ouverte d’un compte rendu — devient
UNE décision unique et répondable dans l’onglet « À toi » (lot QCM existant : `qcm.py`, `<profil>/refonte/qcm/sets/`).
Partout ailleurs (carte, compte rendu, notification, contexte injecté du chat) : statut neutre + lien vers « À toi »,
jamais la question.

Ce module assure la liaison durable et idempotente carte ↔ décision :
- `demander` : crée le lot « À toi » AVANT la mise en attente (le producteur crée la décision, relit le fichier, puis
  bloque la carte avec un motif neutre). Une seule décision par attente : même carte + même question → même lot.
- `balayer` : rattrapage sûr après une panne ou un redémarrage — crée la décision manquante d’une attente déjà posée,
  reprend la bonne carte quand la réponse est arrivée (mécanisme `qcm` existant, une fois par attente), ferme les lots
  dont la carte n’attend plus. Rejouable sans doublon.
- `fermer` : clôt une demande périmée (ou une carte entière) ; le lot sort de « À toi » sans être supprimé.
- `inventaire` : état réel (attentes, décisions ouvertes, fermées, orphelins, doublons) pour vérifier « aucune question
  ailleurs ».
- `etat_carte` : statut neutre + lien à afficher par Mission Control (jamais le texte de la question).

Garde-fous non négociables :
- jamais de sollicitation pour un budget de tour ou un blocage technique récupérable (`est_technique`) ;
- jamais de décision créée ni de reprise pour un arrêt humain ou un verrou de sécurité (colonne Sovol : arrêt sécurité
  préservé, aucun mouvement proposé, aucun contact machine, aucune reprise automatique) ;
- ce module n’écrit JAMAIS de réponse à la place de Thibaud ; répondre passe par la session humaine de « À toi »
  (`qcm.answer`, la validation d’une mission reste réservée à Thibaud).

Bibliothèque standard seulement.
"""
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import unicodedata
from contextlib import closing, contextmanager
from pathlib import Path

import config
import kanban_attente
import qcm

BOARD_RE = re.compile(r'[a-z0-9][a-z0-9_-]{0,40}')
CARD_RE = re.compile(r't_[0-9a-f]{8}')
ID_RE = re.compile(r'[a-z0-9][a-z0-9_.-]{0,63}')
MAX_Q = 400
MAX_AIDE = 1200
MAX_TITRE = 160
# Cible de navigation réelle (web/app.js openTarget : vue pdca, section #atoi-qcm).
LIEN = {'view': 'pdca', 'item': 'qcm'}
STATUT_ATEND = 'Réponse dans À toi'
STATUT_SECURITE = 'Arrêt de sécurité — aucune action'
# Budget de tour / limites de l’agent : jamais une question à Thibaud.
BUDGET = re.compile(r"budget de tour|budget d.?.?it[eé]ration|limite de tours|iteration budget|"
                    r"it[eé]rations? (?:[eé]puis|[eé]puis[eé]es|exhaust)", re.I)
# Blocage technique récupérable : sollicite Thibaud seulement s’il finit par une vraie question.
TECHNIQUE = re.compile(r"timeout|hors d[eé]lai|quota|provider|cr[eé]dentiel(?:s)? (?:refus|rejet)|"
                       r"erreur (?:r[eé]seau|api|transitoire|temporaire)|outils? indisponibles?|"
                       r"worker .*exited|code d.exit|connexion (?:refus|perdue)|ressource indisponible", re.I)
SECURITE = re.compile(r"STOP\s+S[EÉ]CURIT[EÉ]|arr[eê]t\s+(?:de\s+)?s[eé]curit[eé]|collision", re.I)
ARRET = re.compile(r"arr[eê]t[eé]e? par thibaud|arr[eê]t humain|arr[eê]t demand[eé] par thibaud", re.I)
SECURITE_LEVEE = re.compile(r"STOP\s+LEV[EÉ]|reprise autoris[eé]e|feu vert s[eé]curit[eé]", re.I)
# Une question d’ancien compte rendu n’est réconciliée que si elle est récente ; sinon elle est classée périmée.
FRAICHEUR_JOURS = 7
# Action validée par Thibaud, non exécutée après 24 h, qui demande un geste de lui (audit 26/12/2026, amélioration 2).
# Une seule question par action, 3 au maximum, les plus rentables d'abord. Une panne technique n'est JAMAIS une question.
DELAI_GESTE_H = 24
MAX_QUESTIONS_GESTE = 3
# Où faire le geste : le seul écran que Thibaud a sous la main (iMac, Firefox ; vérifié joignable : tiktok.com, hellowork.com…).
LIEU_GESTE = 'Sur ton iMac, dans Firefox'
# Publication TikTok/YouTube (correction 26/12/2026, carte t_7501d8a1) : la session de publication vit dans le Chrome
# social du Ryzen (profil ~/.config/arpagona-social-chrome, CDP 9225), ouvert par le raccourci Bureau
# « YouTube et TikTok ARPAGONA ». Jamais Firefox sur l'iMac : il n'a ni ce profil ni ces cookies.
LIEU_PUBLICATION = ('Sur ton Ryzen, ouvre ta session puis le raccourci « YouTube et TikTok ARPAGONA » du Bureau')
NOTE_PUBLICATION = ('Le navigateur de publication est le Chrome du Ryzen (raccourci « YouTube et TikTok ARPAGONA »), '
                    'pas Firefox sur l\'iMac ; aucun mot de passe à enregistrer dans le coffre.')
SITES_PUBLICATION = ('tiktok.com', 'youtube.com')
# Lots « publication » : demandes créées par la veille des publications validées non faites (26/12/2026, t_7501d8a1).
# Ils ne sont JAMAIS rangés par un balayage (ni `balayer` ni `balayer_gestes`) : seule une réponse de Thibaud
# (qcm.reprendre) ou une clôture explicite les ferme. « La demande ne doit pas se refermer seule. »
GENRE_PUBLICATION = 'publication'
GENRES_PERMANENTS = (GENRE_PUBLICATION,)
# Offre fermée (retirée du site, HTTP 410…) : jamais une question « geste », l'action est close.
OFFRE_FERMEE = re.compile(r"offre (?:ferm[ée]e|close|expir[ée]e|retir[ée]e|annul[ée]e|supprim[ée]e|n[’']?existe plus|"
                          r"n[’']?est plus (?:en ligne|disponible))|n[’']?accepte plus de candidatures|"
                          r"page (?:ferm[ée]e|supprim[ée]e|introuvable|expir[ée]e)|(?:http|statut|code|erreur)\s*410\b|"
                          r"\b410\s*gone\b|plus en ligne", re.I)
# Sites génériques : jamais un « dossier » (comparaison anti-doublon).
SITE_STOP = frozenset({'google.com', 'gmail.com', 'youtube.com', 'arpagona.com', 'gona.arpagona.com', 'example.com',
                       'github.com', 'wikipedia.org', 'free.fr', 'orange.fr', 'laposte.net', 'outlook.com', 'live.com'})
SITE_RE = re.compile(r'\b((?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?:fr|com|net|org|be|ch|io|eu|group|groupe|co|ai|info))\b', re.I)


# Plateformes génériques : jamais un « dossier » à elles seules (le site affiche des offres de clients différents).
PLATEFORMES = frozenset({'tiktok.com', 'hellowork.com', 'linkedin.com', 'free-work.com', 'indeed.fr', 'indeed.com', 'apec.fr',
                         'welcometothejungle.com', 'youtube.com', 'instagram.com', 'x.com', 'facebook.com', 'glassdoor.fr',
                         'lindustrie-recrute.fr', 'leboncoin.fr', 'malt.fr', 'hellopro.fr'})


def _mots(texte):
    """Mots utiles (≥ 4 lettres) d'un texte, en minuscules : sert à repérer un nom de site client dans une autre carte."""
    return set(re.findall(r"[a-zà-ÿ][a-zà-ÿ0-9-]{3,}", str(texte or '').lower()))


def _dockeys(texte):
    """Noms de sites clients (pas les plateformes) cités dans un texte : « thales », « orano »… Anti-doublon par marque."""
    out = set()
    for m in SITE_RE.finditer(str(texte or '').lower()):
        d = m.group(1).lstrip('.')
        if d.startswith('www.'):
            d = d[4:]
        if not d or d in SITE_STOP or any(d == p or d.endswith('.' + p) for p in PLATEFORMES):
            continue
        for part in d.split('.'):
            if len(part) >= 5 and part not in ('jobs', 'group', 'groupe', 'careers', 'emploi', 'recrut', 'myworkdayjobs') \
                    and re.fullmatch(r'[a-z][a-z-]{3,}', part):
                out.add(part)
    return out
PAGE_RE = re.compile(r'https?://[^\s<>"\'`»]+', re.I)
VALIDEE = re.compile(r"\*\*valid[ée]e par thibaud\*\*|thibaud a dit oui\b", re.I)
VALIDATION_QCM = re.compile(r"QCM À toi — .* :\s*Oui\b")
# Panne technique (budget, délai, quota, worker, réseau…) : motif de blocage qui ne devient jamais une question.
PANNES = re.compile(
    r"budget (?:du run|de run|du tour|de tour)?\s*[eé]puis|budget de tour|budget d.?.?it[eé]ration|limite de tours|"
    r"iteration budget|it[eé]rations? (?:[eé]puis|[eé]puis[eé]es|exhaust)|timeout|hors d[eé]lai|quota|provider|"
    r"worker .*exited|code d.exit|outils? indisponibles?|erreur (?:r[eé]seau|api|transitoire|temporaire)|"
    r"connexion (?:refus|perdue)|ressource indisponible|a quitt[ée] vers", re.I)
# Gestes de Thibaud reconnus dans le dernier motif de blocage : (clé, motif texte, phrase pour la question).
GESTES = (
    ('session', re.compile(r"connecte (?:le compte|ton compte)|page de connexion|aucune session .*active|"
                           r"2FA|qr code|session absente", re.I), 'connecter ton compte dans le navigateur'),
    ('coffre', re.compile(r"coffre|identifiants?|mot de passe|cr[ée]er (?:un |le |ton )?compte|cr[ée]ation de compte|"
                          r"se connecter|session (?:interactive|connect[ée]e)", re.I),
     'enregistrer l’accès au site dans le coffre'),
    ('anti-robot', re.compile(r"anti[- ]?(?:bot|robot)|captcha|turnstile|cloudflare|v[ée]rifi(?:e|ez|ier) que vous [eê]tes humain|"
                              r"contr[oô]le de s[ée]curit[ée]|v[ée]rification de s[ée]curit[ée]|bureau physique|chrome visible", re.I),
     'passer le contrôle anti-robot du site'),
    ('humain', re.compile(r"contr[oô]le humain|sans [ée]cran|session visible|fen[eê]tre .*(?:visible|au premier plan)", re.I),
     'faire le contrôle humain dans une session visible'),
    ('profil', re.compile(r"onboarding|compl[ée]ter le profil|profil .*incomplet", re.I), 'compléter ton profil sur le site'),
)
# Dépôt déjà fait (candidature envoyée, carte fille dépôt) : jamais de question, la carte peut être close après relecture.
DEPOT_PREUVE = re.compile(r"d[ée]pos[ée]\s+par\s+t_|candidature\s+envoy[ée]e|votre candidature a [ée]t[ée] envoy[ée]e|"
                          r"d[ée]p[oô]t\s+confirm[ée]", re.I)


class AtoiError(ValueError):
    pass


# -- stockage ---------------------------------------------------------------------------------------------------
def _dossier():
    return Path(qcm.QCM_DIR)


def _fichier_liens():
    return _dossier() / 'liens.json'


def _fichier_verrous():
    return _dossier() / 'verrous-securite.json'


def _lire(path, defaut):
    try:
        d = json.loads(Path(path).read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else defaut
    except (OSError, ValueError):
        return defaut


def _ecrire(path, obj):
    """Écriture atomique relue : le fichier sur disque est vérifié avant de rendre la main."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    data = json.dumps(obj, ensure_ascii=False, indent=1) + '\n'
    with tmp.open('w', encoding='utf-8') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    if _lire(path, None) != obj:
        raise AtoiError('Écriture non relue : %s' % path.name)


@contextmanager
def _verrou():
    """Même verrou fichier que `qcm.py` : création, fermeture et réponse ne se croisent jamais."""
    d = _dossier()
    d.mkdir(parents=True, exist_ok=True)
    f = open(d / '.lock', 'w')
    try:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield
    finally:
        f.close()


def _liens():
    return _lire(_fichier_liens(), {})


def _verrous():
    return _lire(_fichier_verrous(), {})


def ajouter_verrou(card, motif):
    if not CARD_RE.fullmatch(str(card or '')):
        raise AtoiError('Carte invalide')
    with _verrou():
        v = _verrous()
        v[card] = {'motif': ' '.join(str(motif or 'verrou de sécurité').split())[:240], 'le': time.strftime('%Y-%m-%dT%H:%M:%S')}
        _ecrire(_fichier_verrous(), v)
    return {'ok': True, 'carte': card, 'verrou': v[card]}


# -- texte ------------------------------------------------------------------------------------------------------
def _norm(s):
    s = unicodedata.normalize('NFD', str(s or '').lower())
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', ''.join(ch for ch in s if unicodedata.category(ch) != 'Mn')).split())


def empreinte(question):
    return hashlib.sha1(_norm(question).encode()).hexdigest()[:10]


def cle_carte(card, question):
    return 'carte:%s:q%s' % (card, empreinte(question))


def cle_rapport(card, key):
    return 'rapport:%s:%s' % (card, key)


def _lot_id(cle, card):
    return ('atoi-%s-%s' % (str(card)[2:10], hashlib.sha1(cle.encode()).hexdigest()[:8]))[:64]


def est_question(q):
    return bool('?' in str(q or '') or re.search(r'\boui\s*/\s*non\b', str(q or ''), re.I))


def est_technique(q):
    """Budget de tour ou blocage technique récupérable : jamais de sollicitation. Une vraie question à Thibaud passe par
    le producteur (`demander`), pas par un motif de blocage technique adopté après coup."""
    q = str(q or '')
    return bool(BUDGET.search(q) or TECHNIQUE.search(q) or ARRET.search(q))


def _decouper(reason):
    parts = re.split(r'\n\s*Cons[eé]quences\s*:\s*', str(reason or ''), maxsplit=1, flags=re.I)
    return ' '.join(parts[0].split()), (' '.join(parts[1].split()) if len(parts) == 2 else '')


# -- lecture Kanban ---------------------------------------------------------------------------------------------
def _ro(path):
    return closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=5))


def db_path(board):
    """kanban.db du board, même quand l’environnement d’un worker pointe déjà sur le board (`HERMES_KANBAN_DB`)."""
    base = Path(config.KANBAN_DB)
    if board == 'default':
        return base
    if base.parent.name == board:
        return base
    return base.parent / 'kanban' / 'boards' / board / 'kanban.db'


def question_attente(conn, card):
    """Dernière attente `needs_input` d’une carte : {mode, event, statut, question, contexte, brut}, ou None."""
    d = kanban_attente.diagnostic(conn, card)
    if d['mode'] is None:
        return None
    row = conn.execute('select payload from task_events where id=?', (d['event'],)).fetchone()
    p = kanban_attente._payload(row[0] if row else '{}')
    q, c = _decouper(p.get('reason') or '')
    return {'mode': d['mode'], 'event': d['event'], 'statut': d['status'], 'question': q,
            'contexte': c, 'brut': str(p.get('reason') or '')}


def verrou_securite(conn, card, verrous=None):
    """Motif si la carte porte un arrêt de sécurité (déclaré ou inscrit en commentaire), sinon ''. Jamais levé ici."""
    v = _verrous() if verrous is None else verrous
    if card in v:
        return str((v[card] or {}).get('motif') or 'verrou de sécurité')
    try:
        rows = list(conn.execute("select body from task_comments where task_id=? order by id", (card,)))
    except sqlite3.Error:
        return ''
    motif = ''
    for r in rows:
        body = str(r[0] or '')
        if SECURITE_LEVEE.search(body):
            motif = ''
        elif SECURITE.search(body):
            motif = 'arrêt de sécurité inscrit sur la carte'
    return motif


def _lot_path(lot):
    return _dossier() / 'sets' / (lot + '.json')


def _lot_existe(lot):
    return bool(ID_RE.fullmatch(str(lot or ''))) and _lot_path(lot).is_file()


def etat_lot(lot):
    return _lire(_lot_path(lot), None)


def _est_ferme(lot):
    return bool((etat_lot(lot) or {}).get('ferme'))


# -- création d’une décision « À toi » --------------------------------------------------------------------------
def _libelle(valeur):
    texte = ' '.join(str(valeur).split())
    if len(texte) > 240:
        raise AtoiError('Choix trop long : donne l’action et sa conséquence en 240 caractères au plus.')
    return texte


def _choix_par_defaut(recommandation=None, libelles=None):
    lib = libelles or {}
    out = [{'id': 'oui', 'label': _libelle(lib.get('oui') or 'Oui'), 'reco': recommandation == 'oui'},
           {'id': 'non', 'label': _libelle(lib.get('non') or 'Non'), 'reco': recommandation == 'non'}]
    if lib.get('libre') is not False:
        out.append({'id': 'autre', 'label': _libelle(lib.get('libre') or 'Autre réponse…'), 'other': True})
    return out


def _nettoyer_choix(choix, recommandation):
    if not choix:
        return _choix_par_defaut(recommandation)
    out = []
    for c in choix:
        if not isinstance(c, dict) or not ID_RE.fullmatch(str(c.get('id', ''))) or not str(c.get('label', '')).strip():
            raise AtoiError('Choix invalide')
        out.append({'id': c['id'], 'label': _libelle(c['label']),
                    'reco': bool(c.get('reco')), 'other': bool(c.get('other'))})
    if len(out) < 2:
        raise AtoiError('Au moins deux choix (dont une réponse libre)')
    return out


def demander(card, question, board='gona', contexte='', recommandation=None, choix=None, libelles=None,
             duree='20 s', titre=None, origine='carte', ref=None, carte_titre='', exige_point=True, genre=None):
    """Crée (ou retrouve) LA décision « À toi » d’une attente. Idempotent : même carte + même question → même lot.

    À appeler AVANT `kanban_block(kind=needs_input)` : la décision existe et se relit avant que la carte n’attende.
    `genre='geste'` marque une question d’action validée non exécutée (voir `balayer_gestes`).
    """
    if not CARD_RE.fullmatch(str(card or '')):
        raise AtoiError('Carte invalide')
    if not BOARD_RE.fullmatch(str(board or '')):
        raise AtoiError('Board invalide')
    q = ' '.join(str(question or '').split())
    if len(q) < 8 or (exige_point and not est_question(q)):
        raise AtoiError('Question claire requise (une phrase avec « ? »)')
    if len(q) > MAX_Q:
        raise AtoiError('Question trop longue (%d caractères max)' % MAX_Q)
    if recommandation not in (None, 'oui', 'non'):
        raise AtoiError('Recommandation : oui ou non')
    contexte = ' '.join(str(contexte or '').split())[:MAX_AIDE]
    if origine == 'rapport':
        if not re.fullmatch(r'[0-9a-f]{10}', str(ref or '')):
            raise AtoiError('Référence de question invalide')
        cle = cle_rapport(card, ref)
    elif origine == 'carte':
        cle = cle_carte(card, q)
    else:
        raise AtoiError('Origine inconnue')
    with _verrou():
        liens = _liens()
        ancien = liens.get(cle) or {}
        if ancien.get('etat') == 'ferme':
            raise AtoiError('Cette attente est close dans À toi (%s)' % (ancien.get('motif') or 'périmée'))
        if ancien.get('lot') and _lot_existe(ancien['lot']):
            return {'ok': True, 'deja': True, 'lot': ancien['lot'], 'cle': cle, 'lien': LIEN}
        for k, v in liens.items():
            if (v.get('carte') == card and v.get('empreinte') == empreinte(q) and v.get('etat') == 'ouvert'
                    and v.get('lot') and _lot_existe(v['lot'])):
                return {'ok': True, 'deja': True, 'lot': v['lot'], 'cle': k, 'lien': LIEN}
        if origine == 'carte' and (liens.get('carte:%s' % card) or {}).get('etat') == 'ferme':
            raise AtoiError('Cette carte est close dans À toi (%s)' % ((liens.get('carte:%s' % card) or {}).get('motif') or ''))
        lot = _lot_id(cle, card)
        nom = re.sub(r'\bt_[0-9a-f]{8,32}\b', '', str(titre or carte_titre or '')).strip(' —:-')
        if len(nom) > MAX_TITRE:
            nom = nom[:MAX_TITRE - 1].rsplit(' ', 1)[0] + '…'
        if nom.lower() in ('', 'décision', 'question'):
            nom = q if len(q) <= MAX_TITRE else 'À décider'
        item = {'id': 'q1', 'ordre': 1, 'duree': str(duree or '20 s')[:12], 'question': q, 'aide': contexte,
                'choices': _nettoyer_choix(choix, recommandation) if choix else _choix_par_defaut(recommandation, libelles)}
        if origine == 'carte':
            # la reprise de la carte est déjà gérée par qcm (une fois par attente) : aucun lancement en double,
            # même si la carte n'attend plus au moment de la réponse.
            item['declenchement'] = {'*': {'mode': 'aucun'}}
        rec = {'id': lot, 'titre': ' '.join(str(nom).split())[:MAX_TITRE], 'card': card, 'board': board,
               'origine': origine, 'source_key': cle, 'cree_ts': int(time.time()), 'items': [item]}
        if genre:
            rec['genre'] = str(genre)[:16]
        if not ID_RE.fullmatch(lot):
            raise AtoiError('Identifiant de lot invalide')
        _ecrire(_lot_path(lot), rec)          # écriture relue AVANT toute mise en attente
        liens[cle] = {'cle': cle, 'lot': lot, 'carte': card, 'board': board, 'etat': 'ouvert', 'origine': origine,
                      'empreinte': empreinte(q), 'question': q[:MAX_TITRE], 'ts': int(time.time()), 'evenement': None}
        if genre:
            liens[cle]['genre'] = str(genre)[:16]
        _ecrire(_fichier_liens(), liens)
        return {'ok': True, 'deja': False, 'lot': lot, 'cle': cle, 'lien': LIEN}


def lier_evenement(cle, evenement):
    """Mémorise l’événement d’attente (id) que ce lot sert : une attente = un lot."""
    with _verrou():
        liens = _liens()
        v = liens.get(cle)
        if not v:
            return None
        if v.get('evenement') in (None, evenement):
            v['evenement'] = evenement
            _ecrire(_fichier_liens(), liens)
        return v.get('evenement')


def _fermer_lot(lot, motif, etat='ferme'):
    s = etat_lot(lot)
    if s is None:
        return False
    if s.get('ferme'):
        return False
    s['ferme'] = {'motif': ' '.join(str(motif or '').split())[:240], 'le': time.strftime('%Y-%m-%dT%H:%M:%S')}
    _ecrire(_lot_path(lot), s)
    return True


def fermer(card=None, cle=None, motif=''):
    """Clôt une demande périmée : le lot sort de « À toi », rien n’est supprimé, aucune carte n’est relancée."""
    if not motif.strip():
        raise AtoiError('Motif requis')
    if card is not None and not CARD_RE.fullmatch(str(card)):
        raise AtoiError('Carte invalide')
    if not (card or cle):
        raise AtoiError('Carte ou clé requise')
    out = {'ok': True, 'fermes': [], 'card': card}
    with _verrou():
        liens = _liens()
        cibles = [cle] if cle and cle in liens else [k for k, v in liens.items()
                                                      if card and v.get('carte') == card and v.get('etat') == 'ouvert']
        if card and not cibles:
            liens['carte:%s' % card] = {'cle': 'carte:%s' % card, 'carte': card, 'etat': 'ferme', 'lot': None,
                                        'motif': motif[:240], 'ts': int(time.time())}
        for k in cibles:
            v = liens[k]
            v['etat'] = 'ferme'
            v['motif'] = ' '.join(motif.split())[:240]
            v['ferme_ts'] = int(time.time())
            if v.get('lot') and _fermer_lot(v['lot'], motif):
                out['fermes'].append(v['lot'])
        _ecrire(_fichier_liens(), liens)
    return out


def fermer_question(card, key, motif=''):
    """Clôt une question d’un ancien compte rendu (sans lot) : elle n’est plus proposée ni recréée."""
    if not CARD_RE.fullmatch(str(card or '')) or not re.fullmatch(r'[0-9a-f]{10}', str(key or '')):
        raise AtoiError('Carte ou question invalide')
    cle = cle_rapport(card, key)
    with _verrou():
        liens = _liens()
        v = liens.get(cle) or {'cle': cle, 'carte': card, 'origine': 'rapport'}
        v.update(etat='ferme', motif=' '.join(str(motif or 'périmée').split())[:240], ts=int(time.time()))
        if v.get('lot'):
            _fermer_lot(v['lot'], motif or 'périmée')
        liens[cle] = v
        _ecrire(_fichier_liens(), liens)
    return {'ok': True, 'cle': cle}


def questions_closes(card):
    """Questions d’un compte rendu déjà closes (périmées, remplacées, ou carte entière close) : {'toutes', 'cles'}."""
    liens = _liens()
    if (liens.get('carte:%s' % card) or {}).get('etat') == 'ferme':
        return {'toutes': True, 'cles': set()}
    return {'toutes': False, 'cles': {k.rsplit(':', 1)[-1] for k, v in liens.items()
                                      if v.get('carte') == card and v.get('origine') == 'rapport' and v.get('etat') == 'ferme'
                                      and str(k).startswith('rapport:')}}


def _lot_ouvert_carte(card, liens=None):
    """Lien ouvert d’origine « carte » pour cette carte, quel que soit le libellé exact de la question."""
    liens = _liens() if liens is None else liens
    repondu = (None, None)
    for k, v in liens.items():
        if (v.get('carte') == card and v.get('etat') == 'ouvert' and v.get('origine') == 'carte'
                and v.get('lot') and _lot_existe(v['lot']) and not (etat_lot(v['lot']) or {}).get('ferme')):
            if not qcm._complet(etat_lot(v['lot'])):
                return k, v                 # la question sans réponse prime sur une ancienne déjà répondue
            if not repondu[0]:
                repondu = (k, v)
    return repondu


def carte_attend(conn, card):
    """Vrai si la carte attend VRAIMENT une décision de Thibaud : `blocked`/`triage` ET `block_kind='needs_input'`.

    Un blocage technique (`transient`, ex. budget de tour), une limite de capacité (`capability`), une carte prête,
    en cours ou terminée n’est jamais une attente humaine. Rend (attend, statut, genre) pour le motif lisible."""
    try:
        row = conn.execute('select status, block_kind from tasks where id=?', (card,)).fetchone()
    except sqlite3.Error:
        return False, None, ''
    if not row:
        return False, None, ''
    statut, kind = row[0], (row[1] or '')
    return (statut in ('blocked', 'triage') and kind == 'needs_input'), statut, kind


def decision_ouverte(card, board='gona', conn=None):
    """Vrai si la carte a une décision RÉELLEMENT ouverte et répondable dans « À toi » (source unique).

    - board `gona` (tâches du chat) et autres : un lot « À toi » ouvert et non répondu lié à la carte
      (`etat_carte` = `atoi`). Un simple `needs_input` sans décision ne compte pas.
    - board `default` (Pilotage) : la carte elle-même est dans le bloc « À décider » de « À toi »
      (statut blocked/triage ET block_kind needs_input). `conn` est alors requis.
    """
    if board == 'default':
        if conn is None:
            return False
        try:
            row = conn.execute('select status, block_kind from tasks where id=?', (card,)).fetchone()
        except sqlite3.Error:
            return False
        return bool(row and row[0] in ('blocked', 'triage') and (row[1] or '') == 'needs_input')
    try:
        return etat_carte(card, board).get('etat') == 'atoi'
    except Exception:
        return False


def _etat_lisible(statut, kind):
    return (statut or 'introuvable') + ('/' + kind if kind else '')


def _ranger_lot(cle, lot, motif):
    """Range un lot ouvert : ferme le lot (si ce n’est déjà fait) ET clôt son lien. Rejouable, sans suppression,
    n’écrit jamais de réponse : le lien « ouvert » dont le lot est fermé n’est plus compté comme orphelin."""
    with _verrou():
        liens = _liens()
        v = liens.get(cle)
        if not v or v.get('etat') != 'ouvert':
            return False
        lot_ferme = _fermer_lot(lot, motif)
        v['etat'] = 'ferme'
        v['motif'] = ' '.join(str(motif or '').split())[:240]
        v['ferme_ts'] = int(time.time())
        _ecrire(_fichier_liens(), liens)
        return lot_ferme


def _question_de_motif(reason):
    """Question lisible tirée d’un motif de blocage (phrase avec « ? » si elle existe, sinon texte borné)."""
    q, _ = _decouper(reason)
    if len(q) <= MAX_Q:
        return q
    phrases = re.split(r'(?<=[?!])\s+', q)
    for x in phrases:
        if x.rstrip().endswith('?') and 8 <= len(x) <= MAX_Q:
            return x.strip()
    coupe = q[:MAX_Q - 1].rsplit(' ', 1)[0]
    return coupe + (' ?' if not coupe.rstrip().endswith('?') else '')


# -- statut neutre pour Mission Control ------------------------------------------------------------------------
def etat_carte(card, board='gona'):
    """À afficher pour une carte : statut neutre + lien vers « À toi ». Jamais la question, jamais vers le chat."""
    liens = _liens()
    if (liens.get('carte:%s' % card) or {}).get('etat') == 'ferme':
        return {'etat': 'ferme', 'texte': 'Attente clôturée', 'lien': None, 'lot': None}
    ferme = False
    for k, v in liens.items():
        if v.get('carte') != card or not v.get('lot') or not _lot_existe(v['lot']):
            continue
        s = etat_lot(v['lot']) or {}
        if s.get('ferme'):
            ferme = True     # une décision ouverte plus récente (ex. geste) prime sur une ancienne close
            continue
        if v.get('etat') == 'ouvert' and not qcm._complet(s):
            return {'etat': 'atoi', 'texte': STATUT_ATEND, 'lien': LIEN, 'lot': v['lot']}
    if ferme:
        return {'etat': 'ferme', 'texte': 'Attente clôturée', 'lien': None, 'lot': None}
    if card in _verrous():
        return {'etat': 'securite', 'texte': STATUT_SECURITE, 'lien': None, 'lot': None}
    try:
        with _ro(db_path(board)) as conn:
            if verrou_securite(conn, card):
                return {'etat': 'securite', 'texte': STATUT_SECURITE, 'lien': None, 'lot': None}
    except sqlite3.Error:
        pass
    return {'etat': 'aucune', 'texte': '', 'lien': None, 'lot': None}


# -- actions validées non exécutées : une question si un geste de Thibaud manque (audit 26/12/2026) ------------------
def _commentaires(conn, card, limite=40):
    """Derniers commentaires d'une carte : [(auteur, texte, ts)], du plus récent au plus ancien."""
    try:
        return [(r[0], r[1], r[2]) for r in conn.execute(
            'select author, body, created_at from task_comments where task_id=? order by id desc limit ?', (card, limite))]
    except sqlite3.Error:
        return []


def _dernier_blocage(conn, card):
    """(motif, ts) du dernier événement `blocked` de la carte, ou ('', None)."""
    try:
        row = conn.execute("select payload, created_at from task_events where task_id=? and kind='blocked' "
                           "order by id desc limit 1", (card,)).fetchone()
    except sqlite3.Error:
        return '', None
    if not row:
        return '', None
    p = kanban_attente._payload(row[0])
    return str((p or {}).get('reason') or ''), row[1]


def depot_prouve(conn, card):
    """Vrai si un commentaire de la carte porte une preuve de dépôt (candidature envoyée, « Déposé par t_… »).
    Une action déjà déposée n'est JAMAIS reproposée ; la carte peut être close après relecture de la preuve."""
    for author, body, _ in _commentaires(conn, card):
        if author in ('gpt5', 'mission-control', 'system') and DEPOT_PREUVE.search(str(body or '')):
            return True
    return False


def action_validee(conn, carte):
    """Moment (epoch) où Thibaud a validé l'action de la carte, ou None.

    Deux sources : le corps « **Validée par Thibaud** » du gabarit de mission bornée (declencheur.py), ou la réponse
    « Oui » d'un lot QCM de cette carte (commentaire posé par qcm.answer). Rien d'autre n'est une validation.
    """
    ts = None
    if VALIDEE.search(str(carte.get('body') or '')) and carte.get('created_at'):
        ts = float(carte['created_at'])
    for author, body, created in _commentaires(conn, carte['id']):
        if author == 'thibaud' and VALIDATION_QCM.search(str(body or '')):
            c = float(created or 0)
            if c and (ts is None or c > ts):
                ts = c
    return ts


def _phrase_courte(texte, maxi=420):
    t = _decouper(texte)[0]
    if len(t) <= maxi:
        return t
    phrases = re.split(r'(?<=[.!?])\s+', t)
    out = ''
    for ph in phrases:
        if len(out) + len(ph) + 1 > maxi:
            break
        out = (out + ' ' + ph).strip()
    return out or (t[:maxi - 1].rsplit(' ', 1)[0] + '…')


def geste_attendu(motif):
    """Phrase courte du geste de Thibaud attendu d'après le dernier motif de blocage ; '' sinon.

    Une panne technique (budget, délai, quota, worker, réseau) ne devient jamais une question : '' immédiatement.
    """
    t = ' '.join(str(motif or '').split())
    if not t or PANNES.search(t):
        return ''
    trouves = [phrase for _, rx, phrase in GESTES if rx.search(t)]
    return ' et '.join(trouves[:2])[:160]


def _sujet(titre):
    """Sujet court de la carte pour la question (« Externatic », « Nidec Leroy-Somer », « Thales et Orano »)."""
    t = str(titre or '').strip()
    if 'lancer :' in t:
        t = t.split('lancer :', 1)[1]
    elif ' — ' in t:
        t = t.split(' — ', 1)[1]
    t = re.split(r'\s+[—–:]\s+|\s*\(', t)[0].strip(' .?,;')
    t = re.sub(r'^Accord pour cr[ée]er (?:les |le )?compte[s]? ', '', t, flags=re.I)
    return t[:60].rstrip(' .?,;') or str(titre or '')[:60]


def _salaire_estime(carte):
    """Salaire annoncé le plus haut (k€) trouvé dans le titre ou le corps ; 0 si absent. Sert au tri « plus rentable »."""
    txt = '%s %s' % (carte.get('title') or '', carte.get('body') or '')
    vals = [int(x) for x in re.findall(r'(\d{2,3})\s*k\s*€', txt, re.I) if 10 <= int(x) <= 300]
    return max(vals) if vals else 0


def _action_titre(titre):
    """Action à la première personne quand le titre de la carte est un verbe (« Publier IND-05 sur TikTok »),
    sinon ''. Sert à tourner la question « pour que je puisse publier IND-05 sur TikTok ? » plutôt qu'« un dossier »."""
    t = ' '.join(str(titre or '').split())
    t = re.sub(r'\s*\(version [^)]*\)\s*$', '', t).strip(' .?')
    if re.match(r'(?i)^(publier|envoyer|d[ée]poser|r[ée]pondre|relancer|terminer|cr[ée]er|mettre)\b', t) and len(t) <= 90:
        return t[0].lower() + t[1:]
    return ''


def actions_avec_geste(conn, board='gona', maintenant=None):
    """Actions validées par Thibaud, non exécutées après 24 h, qui demandent un geste de lui.

    Rend (eligibles, constat) : chaque éligible = {carte, board, titre, sujet, geste, motif, jours, priorite, salaire,
    valide_ts}, trié « le plus rentable d'abord » (priorité Kanban, salaire annoncé, ancienneté). Le constat classe les
    cartes écartées : technique (panne seule), sans_geste, depot (dépôt prouvé), securite (verrou), arret (arrêt de Thibaud).
    """
    constat = {'technique': [], 'sans_geste': [], 'depot': [], 'securite': [], 'arret': [], 'recent': [],
               'offre_fermee': [], 'doublon': []}
    verrous = _verrous()
    now = float(maintenant if maintenant is not None else time.time())
    try:
        cur = conn.execute("select id,title,status,block_kind,body,created_at,priority from tasks "
                           "where status in ('blocked','triage')")
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    except sqlite3.Error:
        return [], constat
    # Dossiers déjà couverts par une autre carte ouverte : une question « geste » n'est jamais posée deux fois pour le
    # même dossier (même site, ou même nom de site client). Une plateforme générique (TikTok, Hellowork, LinkedIn…)
    # n'est jamais un dossier à elle seule ; une carte close (offre fermée, arrêt de Thibaud) ne couvre rien.
    ouverts = {}
    try:
        for r in conn.execute("select id,title,status,block_kind,body from tasks "
                              "where status in ('todo','ready','running','blocked','triage','scheduled')"):
            t = dict(zip(('id', 'title', 'status', 'block_kind', 'body'), r))
            motif_r, _ = _dernier_blocage(conn, t['id'])
            txt = ' '.join([t.get('title') or '', t.get('body') or '', motif_r])
            ouverts[t['id']] = (_sites(txt), _dockeys(txt), _mots(txt))
    except sqlite3.Error:
        pass
    pre = []
    for carte in rows:
        if (carte.get('block_kind') or '') == 'needs_input':
            continue
        card = carte['id']
        if (_liens().get('carte:%s' % card) or {}).get('etat') == 'ferme':
            continue
        if verrou_securite(conn, card, verrous):
            constat['securite'].append(card)
            continue
        coms = _commentaires(conn, card)
        if ARRET.search(str(carte.get('body') or '')) or any(ARRET.search(str(b or '')) for _, b, _ in coms):
            constat['arret'].append(card)
            continue
        if depot_prouve(conn, card):
            constat['depot'].append(card)
            continue
        motif, _ = _dernier_blocage(conn, card)
        texte_carte = ' '.join([carte.get('title') or '', carte.get('body') or '', motif] +
                               [str(b or '') for _, b, _ in coms])
        if OFFRE_FERMEE.search(texte_carte):
            constat['offre_fermee'].append(card)
            continue
        ts = action_validee(conn, carte)
        if ts is None:
            continue
        jours = (now - ts) / 3600.0
        if jours < DELAI_GESTE_H:
            constat['recent'].append(card)
            continue
        geste = geste_attendu(motif)
        if not geste:
            constat['technique' if PANNES.search(motif or '') else 'sans_geste'].append(card)
            continue
        txt = ' '.join([carte.get('title') or '', carte.get('body') or '', motif])
        pre.append(({'carte': card, 'board': board, 'titre': carte.get('title') or card,
                     'sujet': _sujet(carte.get('title')), 'action': _action_titre(carte.get('title')),
                     'geste': geste, 'motif': _phrase_courte(motif),
                     'site': _domaine_principal(motif), 'page': _page(motif),
                     'jours': int(jours // 24), 'priorite': int(carte.get('priority') or 0),
                     'salaire': _salaire_estime(carte), 'valide_ts': ts}, _sites(txt), _dockeys(txt), _mots(txt)))
    pre.sort(key=lambda p: (-p[0]['priorite'], -p[0]['salaire'], p[0]['valide_ts'], p[0]['carte']))
    cand = {p[0]['carte'] for p in pre}
    autres = {cid: v for cid, v in ouverts.items() if cid not in cand}
    eligibles = []
    for ent, sites, cles, mots in pre:
        if any((v[0] & sites) or (v[1] & cles) or (cles & v[2]) or (v[1] & mots) for v in autres.values()):
            constat['doublon'].append(ent['carte'])
            continue
        eligibles.append(ent)
        autres[ent['carte']] = (sites, cles, mots)
    return eligibles, constat


def _sites(texte):
    """Noms de sites (domaines) cités dans un texte, hors sites génériques. Sert à repérer deux cartes qui couvrent
    le même dossier."""
    out = set()
    for m in SITE_RE.finditer(str(texte or '').lower()):
        d = m.group(1).lstrip('.')
        if d.startswith('www.'):
            d = d[4:]
        if d and d not in SITE_STOP:
            out.add(d)
    return out


def _domaine_principal(texte):
    """Premier site (domaine) cité dans un texte, ou ''."""
    for m in SITE_RE.finditer(str(texte or '').lower()):
        d = m.group(1).lstrip('.')
        if d.startswith('www.'):
            d = d[4:]
        if d and d not in SITE_STOP:
            return d
    return ''


def _page(texte):
    """Première URL https:// citée dans un texte (page à ouvrir), ou ''."""
    m = PAGE_RE.search(str(texte or ''))
    if not m:
        return ''
    u = m.group(0).rstrip('.,;:!?)»')
    return u if len(u) <= 200 else ''


def _avec_site(phrase, site):
    """Phrase du geste avec le site où le faire (« passer le contrôle anti-robot sur hellowork.com »)."""
    if not site:
        return phrase
    if ' du site' in phrase:
        return phrase.replace(' du site', ' sur %s' % site, 1)
    if ' au site' in phrase:
        return phrase.replace(' au site', ' au site %s' % site, 1)
    if ' dans le navigateur' in phrase:
        return phrase.replace(' dans le navigateur', ' sur %s dans le navigateur' % site, 1)
    return '%s sur %s' % (phrase, site)


def est_geste_publication(ent):
    """Vrai si le geste porte sur la publication TikTok/YouTube (site tiktok.com/youtube.com ou action « publier … »)."""
    site = str(ent.get('site') or '').lower()
    if any(site == s or site.endswith('.' + s) for s in SITES_PUBLICATION):
        return True
    return str(ent.get('action') or '').lower().startswith('publier')


def _geste_publication(ent):
    """Phrase du geste de publication, sans coffre : la session vit dans le Chrome social du Ryzen."""
    site = str(ent.get('site') or '').lower()
    if 'tiktok' in site:
        return 'connecter ton compte TikTok dans cette fenêtre'
    if 'youtube' in site:
        return 'connecter la chaîne YouTube ARPAGONA dans cette fenêtre'
    return 'connecter ton compte dans cette fenêtre'


def question_geste(ent):
    """(question, aide, libelles, titre) d'une action validée qui attend un geste de Thibaud. Français simple.

    La question dit OÙ faire le geste. Publication TikTok/YouTube : sur le Ryzen, raccourci Bureau « YouTube et TikTok
    ARPAGONA » (Chrome social, CDP 9225) — jamais Firefox sur l'iMac (correction 26/12/2026, t_7501d8a1). Les autres
    gestes : sur l'iMac, dans Firefox. « Oui » veut dire « geste fait » ; la carte reprend alors toute seule.
    """
    site = ent.get('site') or ''
    publication = est_geste_publication(ent)
    if publication:
        lieu = LIEU_PUBLICATION
        geste = _geste_publication(ent)
    else:
        lieu = LIEU_GESTE
        geste = _avec_site(ent['geste'], site)
    if ent.get('action'):
        q = '%s : peux-tu %s pour que je puisse %s ?' % (lieu, geste, ent['action'])
        titre = 'Action validée — %s' % ent['action']
    else:
        q = '%s : peux-tu %s pour que je termine le dossier « %s » ?' % (lieu, geste, ent['sujet'])
        titre = 'Action validée — %s' % ent['sujet']
    q = ' '.join(q.split())
    if len(q) > MAX_Q:
        q = ' '.join(q.split())[:MAX_Q - 1].rsplit(' ', 1)[0] + ' ?'
    if not q.endswith('?'):
        q = q[:MAX_Q - 1].rsplit(' ', 1)[0] + ' ?'
    page = ent.get('page') or ''
    aide = ('Action validée par toi il y a %d jour%s et pas encore exécutée. Où faire le geste : %s%s. %sCe qui bloque : %s '
            'Réponds « Oui, c’est fait » quand le geste est terminé : la carte reprend et je relance l’action. '
            'Réponds « Non » pour arrêter cette action.' % (
                ent['jours'], 's' if ent['jours'] > 1 else '', lieu,
                (' — page à ouvrir : %s' % page) if page else '',
                (NOTE_PUBLICATION + ' ') if publication else '', ent['motif']))
    aide = ' '.join(aide.split())[:MAX_AIDE]
    libelles = {'oui': "Oui, c’est fait", 'non': 'Non, arrêter cette action'}
    return q, aide, libelles, titre[:MAX_TITRE]


def balayer_gestes(conn, board='gona', maintenant=None):
    """Crée UNE question dans « À toi » par action validée non exécutée après 24 h qui demande un geste de Thibaud ;
    3 au maximum, les plus rentables d'abord. Rejouable sans doublon (une seule question par carte, à vie).
    Jamais : panne technique, verrou de sécurité, arrêt de Thibaud, carte close, dépôt déjà prouvé.
    Coupure de secours : GONA_MC_ATOI_GESTES=0.
    """
    out = {'cree': [], 'deja': 0, 'ferme': [], 'attente': [], 'technique': [], 'sans_geste': [], 'depot': [],
           'securite': [], 'arret': [], 'recent': [], 'offre_fermee': [], 'doublon': []}
    if os.environ.get('GONA_MC_ATOI_GESTES', '1') == '0':
        return out
    eligibles, constat = actions_avec_geste(conn, board, maintenant)
    for k in ('technique', 'sans_geste', 'depot', 'securite', 'arret', 'recent', 'offre_fermee', 'doublon'):
        out[k] = constat[k]
    elig_ids = {e['carte'] for e in eligibles}
    # 1. Range les lots « geste » dont la carte n'attend plus (finie, reprise, sécurité) ou n'est plus éligible.
    try:
        statuts = {r[0]: r[1] for r in conn.execute('select id, status from tasks')}
    except sqlite3.Error:
        statuts = {}
    verrous = _verrous()
    for k, v in list(_liens().items()):
        if v.get('etat') != 'ouvert' or v.get('genre') != 'geste' or v.get('board') != board or not v.get('lot'):
            continue
        if v.get('genre') in GENRES_PERMANENTS:
            continue        # jamais rangé par un balayage (publication : seule une réponse de Thibaud le ferme)
        card = v.get('carte')
        st = statuts.get(card)
        s = etat_lot(v['lot']) or {}
        traite = bool(s.get('ferme') or qcm._complet(s))
        if st not in ('blocked', 'triage'):
            motif = ('réponse dans À toi traitée ; carte plus en attente (%s)' if traite
                     else 'carte plus en attente (%s)') % (st or 'introuvable')
            if _ranger_lot(k, v['lot'], motif):
                out['ferme'].append(v['lot'])
            else:
                out['deja'] += 1
        elif not traite and (card not in elig_ids or verrou_securite(conn, card, verrous)):
            if _ranger_lot(k, v['lot'], 'action plus en attente de geste (%s)' % (st or '?')):
                out['ferme'].append(v['lot'])
            else:
                out['deja'] += 1
    # 2. Crée les questions manquantes dans la limite de 3 ouvertes (les plus rentables d'abord).
    liens = _liens()
    ouverts = [v for v in liens.values() if v.get('genre') == 'geste' and v.get('board') == board
               and v.get('etat') == 'ouvert' and v.get('lot') and _lot_existe(v['lot'])
               and not _est_ferme(v['lot']) and not qcm._complet(etat_lot(v['lot']))]
    deja = {v.get('carte') for v in liens.values()
            if v.get('genre') in ('geste',) + GENRES_PERMANENTS and v.get('board') == board}
    places = max(0, MAX_QUESTIONS_GESTE - len(ouverts))
    for ent in eligibles:
        if ent['carte'] in deja:
            out['deja'] += 1
            continue
        if places <= 0:
            out['attente'].append(ent['carte'])
            continue
        q, aide, libelles, titre = question_geste(ent)
        try:
            res = demander(ent['carte'], q, board=board, contexte=aide, recommandation='oui', libelles=libelles,
                           duree='2 min', titre=titre, carte_titre=ent['titre'], genre='geste')
        except AtoiError:
            out['deja'] += 1
            continue
        if res.get('deja'):
            out['deja'] += 1
        else:
            out['cree'].append(res['lot'])
            places -= 1
    return out


# -- balayage (rattrapage panne / redémarrage) et inventaire ----------------------------------------------------
def _reponses_dir():
    return Path(os.environ.get('GONA_MC_REPONSES_DIR') or (Path(config.PROFILE) / 'refonte/reponses'))


def _qcm_questions_repondues():
    """Questions déjà tranchées dans « À toi » (lots QCM répondus)."""
    done = set()
    try:
        for line in (Path(qcm.QCM_DIR) / 'answers.jsonl').read_text(encoding='utf-8').splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            done.add((r.get('set'), r.get('item')))
    except OSError:
        return []
    out = []
    for st in qcm._sets():
        for it in st.get('items') or []:
            if (st.get('id'), it.get('id')) in done and it.get('question'):
                out.append(it['question'])
    return out


def _rapport_repondu(card, key):
    """Vrai si la question d'un compte rendu a déjà une réponse dans la fiche (refonte/reponses/<carte>.json)."""
    d = _lire(_reponses_dir() / (str(card) + '.json'), {})
    return key in (d.get('answers') or {})


def balayer_rapports(conn, board, jours=FRAICHEUR_JOURS):
    """Questions ouvertes des comptes rendus récents → une décision dans « À toi » (aucune question dans un compte rendu).

    Ne recrée jamais une question close (périmée, remplacée, déjà tranchée dans « À toi » ou dans la fiche).
    """
    import report_decisions as rd
    out = {'cree': [], 'ferme': []}
    since = time.time() - jours * 86400
    deja = _qcm_questions_repondues()
    try:
        rows = list(conn.execute("select id, title, result, completed_at from tasks where status='done' "
                                 "and result is not null and result != '' and completed_at >= ?", (since,)))
    except sqlite3.Error:
        return out
    for r in rows:
        try:
            items = rd.parse(r['result'] or '')
        except Exception:
            continue
        for it in items:
            cle = cle_rapport(r['id'], it['key'])
            if cle in _liens() or _rapport_repondu(r['id'], it['key']):
                continue
            if any(rd.similar(it['question'], q) >= 0.6 for q in deja):
                continue
            try:
                res = demander(r['id'], it['question'], board=board, origine='rapport', ref=it['key'],
                               contexte="Question d'un compte rendu (aucune question ne s'affiche dans un compte rendu).",
                               recommandation=it.get('reco'),
                               titre='Décision — %s' % str(r['title'] or r['id'])[:80])
                if res.get('ok') and not res.get('deja'):
                    out['cree'].append(res['lot'])
            except AtoiError as e:
                out['ferme'].append({'carte': r['id'], 'question': it['question'][:80], 'erreur': str(e)[:120]})
    return out


def balayer(boards=('gona',), reprendre=True):
    """Passe de réconciliation, rejouable : crée la décision manquante, reprend la carte répondue, ferme l’obsolète."""
    out = {'cree': [], 'repris': [], 'ferme': [], 'securite': [], 'technique': [], 'deja': 0, 'erreurs': [], 'rapports': {'cree': [], 'ferme': []},
           'gestes': {'cree': [], 'deja': 0, 'ferme': [], 'attente': [], 'technique': [], 'sans_geste': [], 'depot': [],
                      'securite': [], 'arret': [], 'recent': [], 'offre_fermee': [], 'doublon': []}}
    verrous = _verrous()
    for board in boards:
        path = db_path(board)
        if not Path(path).is_file():
            continue
        try:
            with _ro(path) as conn:
                conn.row_factory = sqlite3.Row
                rows = list(conn.execute("select id, status, block_kind, worker_pid, title from tasks "
                                         "where status in ('blocked','triage') and block_kind='needs_input'"))
                for r in rows:
                    card = r['id']
                    try:
                        liaisons = _liens()
                        if (liaisons.get('carte:%s' % card) or {}).get('etat') == 'ferme':
                            continue
                        if verrou_securite(conn, card, verrous):
                            out['securite'].append(card)
                            continue
                        qt = question_attente(conn, card)
                        cle, v = _lot_ouvert_carte(card, liaisons)
                        if not v:
                            if not qt or not qt['question'] or est_technique(qt['brut'] or qt['question']):
                                out['technique'].append(card)
                                continue
                            cle = cle_carte(card, qt['question'])
                            v = liaisons.get(cle) or {}
                            if v.get('etat') == 'ferme':
                                continue
                            if not (v.get('lot') and _lot_existe(v['lot'])):
                                res = demander(card, _question_de_motif(qt['brut'] or qt['question']), board=board,
                                               contexte=qt['contexte'] or ('Carte : ' + (r['title'] or card)),
                                               titre='Décision — ' + (r['title'] or card), carte_titre=(r['title'] or card),
                                               exige_point=False)
                                out['cree'].append(res['lot'])
                                cle = res['cle']
                            else:
                                out['deja'] += 1
                        else:
                            out['deja'] += 1
                        if qt:
                            lier_evenement(cle, qt['event'])
                        if reprendre:
                            v = _liens().get(cle) or {}
                            s = etat_lot(v.get('lot') or '')
                            if s and not s.get('ferme') and qcm._complet(s):
                                rr = qcm.reprendre(v['lot'])
                                etat = ((rr or {}).get('reprise') or {}).get('etat')
                                if etat == 'faite':
                                    out['repris'].append({'lot': v['lot'], 'carte': card})
                                elif etat == 'echec':
                                    out['erreurs'].append({'carte': card, 'erreur': ((rr or {}).get('reprise') or {}).get('msg', 'reprise en échec')})
                    except Exception as e:   # noqa: BLE001 — une carte ne bloque pas le balayage
                        out['erreurs'].append({'carte': card, 'erreur': str(e)[:160]})
                out['rapports'] = balayer_rapports(conn, board)
                # Actions validées non exécutées après 24 h qui demandent un geste de Thibaud : une question chacune,
                # 3 au maximum, jamais une panne technique (audit 26/12/2026, amélioration 2).
                g = balayer_gestes(conn, board)
                for k in ('cree', 'ferme', 'attente', 'technique', 'sans_geste', 'depot', 'securite', 'arret', 'recent',
                          'offre_fermee', 'doublon'):
                    out['gestes'][k].extend(g.get(k) or [])
                out['gestes']['deja'] += int(g.get('deja') or 0)
                # Range les lots d’origine « carte » dont la carte n’attend plus une décision (même critère que
                # l’inventaire : blocked/triage ET needs_input). Jamais les lots de compte rendu ni les lots « geste »
                # (rangés par `balayer_gestes`). Le lien est clos avec le lot : aucun orphelin après un rangement.
                for k, v in list(_liens().items()):
                    if v.get('etat') != 'ouvert' or not v.get('lot') or v.get('board') != board or v.get('origine') != 'carte':
                        continue
                    if v.get('genre') in ('geste',) + GENRES_PERMANENTS:
                        continue
                    try:
                        attend, etat, kind = carte_attend(conn, v.get('carte'))
                    except sqlite3.Error as e:
                        out['erreurs'].append({'carte': v.get('carte'), 'erreur': str(e)[:160]})
                        continue
                    if attend:
                        continue
                    # Fenêtre de course (essai C, 26/12/2026, t_694aa011) : un worker qui vient de créer son lot
                    # n'a pas encore appelé kanban_block ; la carte est encore `running`. Fermer ce lot neuf
                    # efface la vraie question et le balayage recrée ensuite un doublon « En attente de ta
                    # réponse dans À toi (lot …) » que Thibaud seul peut voir. On laisse au worker le temps
                    # de bloquer (1 h : durée p90 d'un passage = 43 min).
                    # La protection cesse dès que la carte a bloqué sur ce lot (essai C2, 27/12/2026, t_f6f6b1f4) :
                    # sinon un lot déjà répondu reste ouvert, et sa vieille réponse relance la carte à la place de
                    # la réponse attendue à la question suivante.
                    ts_lot = int(v.get('ts') or 0)
                    if etat == 'running' and int(time.time()) - ts_lot < 3600 and not conn.execute(
                            "select 1 from task_events where task_id=? and kind in ('blocked','block_loop_detected') "
                            "and created_at>=? limit 1", (v.get('carte'), ts_lot)).fetchone():
                        continue
                    s = etat_lot(v['lot']) or {}
                    motif = ('réponse dans À toi traitée ; carte plus en attente (%s)' if (s.get('ferme') or qcm._complet(s))
                             else 'carte plus en attente (%s)') % _etat_lisible(etat, kind)
                    if _ranger_lot(k, v['lot'], motif):
                        out['ferme'].append(v['lot'])
                    else:
                        out['deja'] += 1
        except sqlite3.Error as e:
            out['erreurs'].append({'board': board, 'erreur': str(e)[:160]})
    return out


def inventaire(boards=('gona',)):
    """État réel pour la condition de fin : chaque attente humaine a une décision unique dans « À toi », sans orphelin."""
    snap = qcm.snapshot()
    items = snap['items']
    lots_ouverts = {l['id']: l for l in snap['lots'] if l['repondues'] < l['total']}
    liens = _liens()
    verrous = _verrous()
    attentes, orphelins = [], []
    for board in boards:
        path = db_path(board)
        if not Path(path).is_file():
            continue
        try:
            with _ro(path) as conn:
                conn.row_factory = sqlite3.Row
                rows = list(conn.execute("select id, title, status, block_kind, worker_pid from tasks "
                                         "where status in ('blocked','triage') and block_kind='needs_input'"))
                for r in rows:
                    card = r['id']
                    ent = {'carte': card, 'board': board, 'titre': (r['title'] or '')[:90], 'statut': r['status']}
                    if (liens.get('carte:%s' % card) or {}).get('etat') == 'ferme':
                        ent['etat'] = 'ferme'
                    elif verrou_securite(conn, card, verrous):
                        ent['etat'] = 'securite'
                    else:
                        k_ouv, v = _lot_ouvert_carte(card, liens)
                        s = etat_lot(v['lot']) if v else None
                        if s is not None:
                            ent['etat'] = 'repondu' if qcm._complet(s) else 'atoi'
                            ent['lot'] = v['lot']
                        else:
                            qt = question_attente(conn, card)
                            if not qt or not qt['question'] or est_technique(qt['brut'] or qt['question']):
                                ent['etat'] = 'technique'
                            else:
                                cle = cle_carte(card, qt['question'])
                                lien = liens.get(cle) or next(
                                    (x for x in liens.values() if x.get('carte') == card and x.get('etat') == 'ferme'
                                     and x.get('empreinte') == empreinte(qt['question'])), {})
                                if lien.get('etat') == 'ferme':
                                    ent['etat'] = 'ferme'
                                else:
                                    ent['etat'] = 'orphelin'
                    attentes.append(ent)
        except sqlite3.Error as e:
            orphelins.append({'board': board, 'motif': 'base illisible : %s' % str(e)[:120]})
    # lots « geste » (action validée non exécutée, geste de Thibaud) et lots « publication » (publication validée non
    # faite, permanente jusqu'à réponse de Thibaud) : même règle d'unicité que les autres décisions de carte. Un lot
    # « publication » n'est jamais compté orphelin parce que la carte a bougé : seule une réponse le ferme.
    for k, v in liens.items():
        if v.get('etat') != 'ouvert' or v.get('genre') not in ('geste',) + GENRES_PERMANENTS or not v.get('lot'):
            continue
        if not _lot_existe(v['lot']):
            orphelins.append({'lot': v['lot'], 'motif': 'fichier du lot introuvable'})
            continue
        s = etat_lot(v['lot']) or {}
        etat = 'repondu' if qcm._complet(s) else ('ferme' if s.get('ferme') else 'atoi')
        genre = v.get('genre')
        actif = True
        try:
            with _ro(db_path(v.get('board') or 'gona')) as c2:
                r2 = c2.execute('select status from tasks where id=?', (v.get('carte'),)).fetchone()
                actif = bool(r2 and r2[0] in ('blocked', 'triage'))
        except sqlite3.Error:
            actif = True
        if genre == 'geste' and etat != 'repondu' and not actif and not _est_ferme(v['lot']):
            orphelins.append({'lot': v['lot'], 'carte': v.get('carte'), 'motif': 'lot ouvert alors que la carte n’attend plus'})
        attentes.append({'carte': v.get('carte'), 'board': v.get('board'), 'titre': str(v.get('question') or '')[:90],
                         'statut': 'blocked', 'etat': etat, 'lot': v['lot'], 'genre': genre})
    # orphelins : liens ouverts dont le lot a disparu, lien ouvert dont le lot est déjà rangé, ou lot « carte »
    # ouvert alors que la carte n’attend plus (critère unique : blocked/triage ET needs_input)
    for k, v in liens.items():
        if v.get('etat') != 'ouvert' or not v.get('lot'):
            continue
        if not _lot_existe(v['lot']):
            orphelins.append({'lot': v['lot'], 'motif': 'fichier du lot introuvable'})
        elif v.get('origine') == 'carte' and not any(a['carte'] == v.get('carte') and a['etat'] in ('atoi', 'repondu') for a in attentes):
            orphelins.append({'lot': v['lot'], 'carte': v.get('carte'), 'motif':
                              'lien ouvert alors que le lot est déjà rangé' if _est_ferme(v['lot'])
                              else 'lot ouvert alors que la carte n’attend plus'})
    # doublons : deux décisions ouvertes pour la même question sur la même carte
    groupes, doublons = {}, []
    for it in items:
        cle = (it.get('card'), (liens.get(it['set']) or {}).get('empreinte') or empreinte(it.get('question')))
        groupes.setdefault(cle, []).append(it['set'])
    for cle, sets in groupes.items():
        if len(set(sets)) > 1:
            doublons.append({'carte': cle[0], 'lots': sorted(set(sets)), 'question': next(i['question'][:80] for i in items if i['set'] in sets)})
    # questions des comptes rendus récents : tranchées dans À toi, closes, ou orphelines (aucune ne doit rester hors « À toi »)
    rapports = []
    try:
        import report_decisions as rd
    except Exception:
        rd = None
    repondues = _qcm_questions_repondues() if rd is not None else []
    if rd is not None:
        for board in boards:
            path = db_path(board)
            if not Path(path).is_file():
                continue
            try:
                with _ro(path) as conn:
                    conn.row_factory = sqlite3.Row
                    rows = list(conn.execute("select id, result from tasks where status='done' and result is not null "
                                             "and result != '' and completed_at >= ?", (time.time() - FRAICHEUR_JOURS * 86400,)))
                    for r in rows:
                        for it in rd.parse(r['result'] or ''):
                            cle = cle_rapport(r['id'], it['key'])
                            v = liens.get(cle) or {}
                            if ((liens.get('carte:%s' % r['id']) or {}).get('etat') == 'ferme' or v.get('etat') == 'ferme'
                                    or _rapport_repondu(r['id'], it['key'])):
                                etat = 'ferme'
                            elif v.get('lot') and _lot_existe(v['lot']):
                                st = etat_lot(v['lot']) or {}
                                etat = 'repondu' if qcm._complet(st) else 'atoi'
                            elif any(rd.similar(it['question'], q) >= 0.6 for q in repondues):
                                etat = 'repondu'
                            else:
                                etat = 'orphelin'
                                orphelins.append({'carte': r['id'], 'question': it['question'][:90], 'motif': 'question de compte rendu hors de À toi'})
                            rapports.append({'carte': r['id'], 'etat': etat})
            except sqlite3.Error as e:
                orphelins.append({'board': board, 'motif': 'base illisible : %s' % str(e)[:120]})
    attendus = [a for a in attentes if a['etat'] == 'atoi']
    return {'attentes': attentes, 'rapports': rapports,
            'nb_attentes': len(attentes),
            'nb_atoi': len(attendus),
            'lots_ouverts': sorted(lots_ouverts),
            'questions_ouvertes': len(items),
            'fermes': sum(1 for v in liens.values() if v.get('etat') == 'ferme'),
            'verrous': sorted(verrous),
            'orphelins': orphelins,
            'doublons': doublons,
            'ok': not orphelins and not doublons and all(a['etat'] in ('atoi', 'repondu', 'ferme', 'securite', 'technique') for a in attentes)}


# -- CLI --------------------------------------------------------------------------------------------------------
def _parse_choix(argv):
    """Libellés des choix : --choix-oui/-non/-libre, ou --choix "id=libellé" répété ; --reco oui|non marque le choix recommandé."""
    reco, libelles, choix = None, {}, None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == '--reco' and i + 1 < len(argv):
            reco = argv[i + 1].strip().lower()
            i += 2
        elif a == '--choix-oui' and i + 1 < len(argv):
            libelles['oui'] = argv[i + 1]; i += 2
        elif a == '--choix-non' and i + 1 < len(argv):
            libelles['non'] = argv[i + 1]; i += 2
        elif a == '--choix-libre' and i + 1 < len(argv):
            libelles['libre'] = argv[i + 1]; i += 2
        elif a == '--sans-libre':
            libelles['libre'] = False; i += 1
        elif a == '--choix' and i + 1 < len(argv):
            cid, _, lab = argv[i + 1].partition('=')
            choix = choix or []
            choix.append({'id': cid.strip(), 'label': lab.strip() or cid.strip()})
            i += 2
        else:
            i += 1
    if reco not in (None, 'oui', 'non'):
        raise AtoiError('--reco : oui ou non')
    return reco, libelles, choix


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else ''
    a = argv[1:]

    def opt(nom, defaut=''):
        if nom in a:
            i = a.index(nom)
            return a[i + 1] if i + 1 < len(a) else defaut
        return defaut

    try:
        if cmd == 'demander':
            reco, libelles, choix = _parse_choix(a)
            texte = ' '.join((opt('--question') or '').split())
            if len(texte) > 180 or texte.count('?') > 1 or re.search(r'\bt_[0-9a-f]{8,32}\b|needs_input|kanban_block', texte):
                raise AtoiError('Écris une seule question en français simple (180 caractères max), sans code de carte. Place les détails dans --contexte.')
            if len(opt('--contexte') or '') > MAX_AIDE:
                raise AtoiError('Résume le contexte en %d caractères, enjeu d’abord.' % MAX_AIDE)
            res = demander(opt('--carte'), opt('--question'), board=opt('--board', 'gona'), contexte=opt('--contexte'),
                           recommandation=reco, choix=choix, libelles=libelles, duree=opt('--duree', '20 s'),
                           titre=opt('--titre') or None, origine=opt('--origine', 'carte'), ref=opt('--ref') or None,
                           carte_titre=opt('--titre-carte'))
            res['consigne'] = ('Décision créée dans À toi (lot %s). Bloque maintenant la carte avec un motif NEUTRE : '
                               '« En attente de ta réponse dans À toi », sans aucune question.' % res['lot'])
            print(json.dumps(res, ensure_ascii=False))
            return 0
        if cmd == 'balayer':
            boards = tuple(x for x in opt('--boards', 'gona').split(',') if x)
            print(json.dumps(balayer(boards=boards, reprendre='--sans-reprise' not in a), ensure_ascii=False))
            return 0
        if cmd == 'gestes':
            boards = tuple(x for x in opt('--boards', 'gona').split(',') if x)
            res = {}
            for b in boards:
                with _ro(db_path(b)) as conn:
                    conn.row_factory = sqlite3.Row
                    elig, constat = actions_avec_geste(conn, b)
                for e in elig:
                    e['question'] = question_geste(e)[0]
                res[b] = dict(constat, eligibles=elig)
            print(json.dumps(res, ensure_ascii=False, indent=1))
            return 0
        if cmd == 'inventaire':
            inv = inventaire()
            print(json.dumps(inv, ensure_ascii=False, indent=1))
            return 0 if inv['ok'] else 2
        if cmd == 'fermer':
            print(json.dumps(fermer(card=opt('--carte') or None, cle=opt('--cle') or None, motif=opt('--motif')), ensure_ascii=False))
            return 0
        if cmd == 'verrou':
            print(json.dumps(ajouter_verrou(opt('--carte'), opt('--motif')), ensure_ascii=False))
            return 0
        if cmd == 'etat':
            print(json.dumps(etat_carte(opt('--carte'), opt('--board', 'gona')), ensure_ascii=False))
            return 0
        print(__doc__)
        return 2
    except AtoiError as e:
        print(json.dumps({'ok': False, 'erreur': str(e)}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    sys.exit(main())
