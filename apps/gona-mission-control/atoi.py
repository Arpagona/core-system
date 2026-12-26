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
def _choix_par_defaut(recommandation=None, libelles=None):
    lib = libelles or {}
    out = [{'id': 'oui', 'label': ' '.join(str(lib.get('oui') or 'Oui').split())[:80], 'reco': recommandation == 'oui'},
           {'id': 'non', 'label': ' '.join(str(lib.get('non') or 'Non').split())[:80], 'reco': recommandation == 'non'}]
    if lib.get('libre') is not False:
        out.append({'id': 'autre', 'label': ' '.join(str(lib.get('libre') or 'Autre réponse…').split())[:80], 'other': True})
    return out


def _nettoyer_choix(choix, recommandation):
    if not choix:
        return _choix_par_defaut(recommandation)
    out = []
    for c in choix:
        if not isinstance(c, dict) or not ID_RE.fullmatch(str(c.get('id', ''))) or not str(c.get('label', '')).strip():
            raise AtoiError('Choix invalide')
        out.append({'id': c['id'], 'label': ' '.join(str(c['label']).split())[:120],
                    'reco': bool(c.get('reco')), 'other': bool(c.get('other'))})
    if len(out) < 2:
        raise AtoiError('Au moins deux choix (dont une réponse libre)')
    return out


def demander(card, question, board='gona', contexte='', recommandation=None, choix=None, libelles=None,
             duree='20 s', titre=None, origine='carte', ref=None, carte_titre='', exige_point=True):
    """Crée (ou retrouve) LA décision « À toi » d’une attente. Idempotent : même carte + même question → même lot.

    À appeler AVANT `kanban_block(kind=needs_input)` : la décision existe et se relit avant que la carte n’attende.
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
        nom = titre or ('Décision — %s' % (carte_titre or card))
        item = {'id': 'q1', 'ordre': 1, 'duree': str(duree or '20 s')[:12], 'question': q, 'aide': contexte,
                'choices': _nettoyer_choix(choix, recommandation) if choix else _choix_par_defaut(recommandation, libelles)}
        if origine == 'carte':
            # la reprise de la carte est déjà gérée par qcm (une fois par attente) : aucun lancement en double,
            # même si la carte n'attend plus au moment de la réponse.
            item['declenchement'] = {'*': {'mode': 'aucun'}}
        rec = {'id': lot, 'titre': ' '.join(str(nom).split())[:MAX_TITRE], 'card': card, 'board': board,
               'origine': origine, 'source_key': cle, 'cree_ts': int(time.time()), 'items': [item]}
        if not ID_RE.fullmatch(lot):
            raise AtoiError('Identifiant de lot invalide')
        _ecrire(_lot_path(lot), rec)          # écriture relue AVANT toute mise en attente
        liens[cle] = {'cle': cle, 'lot': lot, 'carte': card, 'board': board, 'etat': 'ouvert', 'origine': origine,
                      'empreinte': empreinte(q), 'question': q[:MAX_TITRE], 'ts': int(time.time()), 'evenement': None}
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
    for k, v in liens.items():
        if (v.get('carte') == card and v.get('etat') == 'ouvert' and v.get('origine') == 'carte'
                and v.get('lot') and _lot_existe(v['lot']) and not (etat_lot(v['lot']) or {}).get('ferme')):
            return k, v
    return None, None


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
    for k, v in liens.items():
        if v.get('carte') != card or not v.get('lot') or not _lot_existe(v['lot']):
            continue
        s = etat_lot(v['lot']) or {}
        if s.get('ferme'):
            return {'etat': 'ferme', 'texte': 'Attente clôturée', 'lien': None, 'lot': None}
        if v.get('etat') == 'ouvert' and not qcm._complet(s):
            return {'etat': 'atoi', 'texte': STATUT_ATEND, 'lien': LIEN, 'lot': v['lot']}
    if card in _verrous():
        return {'etat': 'securite', 'texte': STATUT_SECURITE, 'lien': None, 'lot': None}
    try:
        with _ro(db_path(board)) as conn:
            if verrou_securite(conn, card):
                return {'etat': 'securite', 'texte': STATUT_SECURITE, 'lien': None, 'lot': None}
    except sqlite3.Error:
        pass
    return {'etat': 'aucune', 'texte': '', 'lien': None, 'lot': None}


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
    out = {'cree': [], 'repris': [], 'ferme': [], 'securite': [], 'technique': [], 'deja': 0, 'erreurs': [], 'rapports': {'cree': [], 'ferme': []}}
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
                # Range les lots d’origine « carte » dont la carte n’attend plus une décision (même critère que
                # l’inventaire : blocked/triage ET needs_input). Jamais les lots de compte rendu. Le lien est clos
                # avec le lot : aucun orphelin après un rangement.
                for k, v in list(_liens().items()):
                    if v.get('etat') != 'ouvert' or not v.get('lot') or v.get('board') != board or v.get('origine') != 'carte':
                        continue
                    try:
                        attend, etat, kind = carte_attend(conn, v.get('carte'))
                    except sqlite3.Error as e:
                        out['erreurs'].append({'carte': v.get('carte'), 'erreur': str(e)[:160]})
                        continue
                    if attend:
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
