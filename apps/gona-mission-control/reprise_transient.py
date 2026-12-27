#!/usr/bin/env python3
"""Reprise automatique d'une carte Kanban arrêtée par son budget (audit 26/12/2026, amélioration 4).

Script SANS MODÈLE, prévu pour tourner toutes les 10 min (cron Hermes `no_agent`). Il ne traite qu'UN cas :
une carte que le worker a laissée `blocked` + `block_kind=transient` sur un motif de budget épuisé (ou le `triage` que
le disjoncteur du noyau Hermes pose après une première reprise, même motif). Cette carte repart avec son dernier
commentaire (point de reprise rappelé dans le commentaire de reprise), deux fois au plus ; au-delà, une alerte, jamais
une question à Thibaud.

Ce que le script ne fait JAMAIS (exclusions, avant toute écriture) :
- arrêt humain (Thibaud a arrêté ou mis en pause la carte) ;
- verrou de sécurité (registre `verrous-securite.json`, « arrêt de sécurité », « STOP SÉCURITÉ ») ;
- mouvement machine (imprimante, G-code, firmware, CNC…) ;
- carte dont l'effet externe a pu être déjà réalisé (publication, envoi, dépôt, fusion) ;
- blocage qui n'est pas un budget (délai, quota, provider, worker…), carte sans responsable, worker encore actif.

Vérifié avant écriture (27/12/2026) : le noyau Hermes ne relance pas ces cartes (`unblock_task` garde
`block_recurrences`, `BLOCK_RECURRENCE_LIMIT = 2` → triage) ; `atoi.balayer` ne traite que `block_kind=needs_input` ;
le superviseur v2 ne surveille que les cartes `running`. Aucun autre mécanisme ne reprend les cartes `transient`.

Usage :
    python3 reprise_transient.py passer [--board gona] [--dry-run]   # passe réelle (cron) — n'imprime que les alertes
    python3 reprise_transient.py etat                                # état des reprises (lecture)
    <python du venv Hermes> reprise_transient.py triage <db> <carte> <événement>   # sortie de triage (interne)

Bibliothèque standard seulement (hors `triage`, qui importe le noyau Hermes comme `qcm_reprise_triage.py`).
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import atoi   # noqa: E402  (registre des verrous, verrou fichier, chemins du board)
import config   # noqa: E402
import kanban_attente   # noqa: E402
import qcm   # noqa: E402

AUTEUR = 'gona-reprise'
MAX_REPRISES = 2
HERMES_PY = config.HERMES_SRC / 'venv/bin/python'
LOG = Path(os.environ.get('GONA_REPRISE_LOG', str(Path(config.PROFILE) / 'logs' / 'reprise-transient.jsonl')))
# Motif de budget épuisé (relevé sur les vrais blocages : « Budget de tour épuisé », « Budget d'exécution de la session
# épuisé », « Budget de temps de la carte épuisé », « Limite de temps du worker atteinte », « budget d'itérations épuisé »).
BUDGET = re.compile(
    r"budget[^.\n]{0,45}?[eé]puis|budget de tour|budget d['’ ]?it[ée]ration|limite de temps du worker|"
    r"iteration budget|it[ée]rations? [eé]puis|turn budget|budget[^.\n]{0,30}exhaust", re.I)
# Arrêt humain : jamais relancé, même si le motif parle de budget.
ARRET_HUMAIN = re.compile(
    r"arr[eê]t[eé]?e? par thibaud|arr[eê]t humain|arr[eê]t demand[eé] par thibaud|pause d[eé]cid[eé]e par thibaud|"
    r"thibaud a (?:arr[eê]t[eé]|mis en pause|demand[eé] l['’]arr[eê]t)|arr[eê]t[eé]?e? depuis le chat", re.I)
# Ordre d'arrêt écrit par Thibaud lui-même dans un commentaire de la carte.
STOP_THIBAUD = re.compile(r"\barr[êe]te(?:z)?\b|\bstop\b|\bpause\b|\bannule(?:z)?\b|\bne (?:fais|continue|relance) pas\b|\bon arr[êe]te\b", re.I)
# Mouvement machine : aucun.
MACHINE = re.compile(
    r"sovol|mouvement machine|commande machine|imprimante|impression 3d|g-?code|klipper|marlin|firmware|"
    r"flash(?:age)? (?:du|de la|de l'|d'un)|cnc|plotter|laser|moteur pas [àa] pas|extrudeuse|buse\b|"
    r"d[ée]placement de la machine|axe z|axe x\b", re.I)
# Effet externe possiblement déjà réalisé : publication, envoi, dépôt, fusion.
EFFET_EXTERNE = re.compile(
    r"candidature (?:envoy[ée]e|d[ée]pos[ée]e|confirm[ée]e)|d[ée]pos[ée]e?s?\s+(?:par\s+t_|sur\s|aupr[èe]s\s|confirm[ée])|"
    r"publication (?:faite|r[ée]ussie|confirm[ée]e|effectu[ée]e|publi[ée]e)|publi[ée]e?s?\s+(?:sur|en ligne|avec succ[èe]s)|"
    r"(?:mail|courriel|message|e-?mail)\s+envoy[ée]|envoy[ée]e?s?\s+[àa]\s+[A-ZÉÈ][\w-]+|"
    r"pull request\s*(?:#\d+\s*)?(?:fusionn[ée]e|merg[ée]e|pouss[ée]e)|\bPR\s*#?\d*\s*(?:fusionn[ée]e|merg[ée]e)|"
    r"\bfusionn[ée]e?s?\b|\bmerg[ée]e?s?\b", re.I)
# Négations qui annulent un motif (« rien publié », « aucun contact machine », « non fusionné »).
NEGATION = re.compile(r"\b(?:aucun[e]?|rien|pas|sans|non|jamais|interdit|exclu|exclure|ne pas)\b", re.I)
# Commentaires lus pour les exclusions (les derniers, du plus récent au plus ancien).
COMMENTAIRES_LUS = 12
EXTRAIT = 400


def _etat_path():
    return Path(qcm.QCM_DIR) / 'reprise-transient.json'


def _lire_etat():
    try:
        d = json.loads(_etat_path().read_text(encoding='utf-8'))
        return d if isinstance(d, dict) and isinstance(d.get('cartes'), dict) else {'cartes': {}}
    except (OSError, ValueError):
        return {'cartes': {}}


def _ecrire_etat(etat):
    """Écriture atomique relue (même geste que `atoi._ecrire`)."""
    p = _etat_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    with tmp.open('w', encoding='utf-8') as f:
        json.dump(etat, f, ensure_ascii=False, indent=1)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)
    return _lire_etat() == etat


def _journaliser(rec):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open('a', encoding='utf-8') as f:
            f.write(json.dumps(dict(rec, ts=time.strftime('%Y-%m-%dT%H:%M:%S')), ensure_ascii=False) + '\n')
    except OSError:
        pass


# -- lecture Kanban -----------------------------------------------------------------------------------------------
def _ro(path):
    from contextlib import closing
    return closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=5))


def _payload(raw):
    try:
        p = json.loads(raw or '{}')
    except (TypeError, ValueError):
        return {}
    return p if isinstance(p, dict) else {}


def diagnostic(conn, card):
    """Carte arrêtée par un blocage `transient` (ou le triage du disjoncteur, même type), ou mode None + raison."""
    conn.row_factory = sqlite3.Row
    t = conn.execute('select status, assignee, block_kind, worker_pid, title from tasks where id=?', (card,)).fetchone()
    if t is None:
        return {'mode': None, 'event': None, 'status': None, 'why': 'carte introuvable', 'reason': '', 'title': ''}
    status = t['status']
    base = {'mode': None, 'event': None, 'status': status, 'reason': '', 'title': t['title'] or ''}
    out = lambda why: dict(base, why=why)
    if status not in ('blocked', 'triage'):
        return out('la carte n’est pas arrêtée (statut %s)' % status)
    if not (t['assignee'] or '').strip():
        return out('carte sans responsable : jamais relancée automatiquement')
    if (t['block_kind'] or '') != 'transient':
        return out('blocage %s : pas une panne passagère' % (t['block_kind'] or 'sans type'))
    if t['worker_pid']:
        return out('un worker est encore actif')
    marks = ','.join('?' * len(kanban_attente.BENIGN))
    last = conn.execute('select id, kind, payload from task_events where task_id=? and kind not in (%s) '
                        'order by id desc limit 1' % marks, (card, *kanban_attente.BENIGN)).fetchone()
    p = _payload(last['payload']) if last else {}
    if status == 'blocked':
        if not last or last['kind'] != 'blocked' or p.get('kind') != 'transient':
            return out('le blocage ne vient pas d’une panne passagère')
    elif not last or last['kind'] != 'block_loop_detected' or p.get('kind') != 'transient':
        return out('triage sans boucle transient : non repris')
    return {'mode': ('blocked' if status == 'blocked' else 'triage'), 'event': int(last['id']), 'status': status,
            'why': '', 'reason': str(p.get('reason') or ''), 'title': t['title'] or ''}


def _commentaires(conn, card, limite=COMMENTAIRES_LUS):
    try:
        return [(r[0] or '', str(r[1] or ''), r[2]) for r in conn.execute(
            'select author, body, created_at from task_comments where task_id=? order by id desc limit ?', (card, limite))]
    except sqlite3.Error:
        return []


def _positif(texte, rx):
    """Vrai si le motif apparaît sans négation dans sa phrase (« rien publié » ne compte pas)."""
    t = str(texte or '')
    for m in rx.finditer(t):
        avant = re.split(r'[.!?\n;:]', t[max(0, m.start() - 32):m.start()])[-1]
        if not NEGATION.search(avant):
            return True
    return False


def exclusion(conn, card, reason, titre='', verrous=None):
    """Motif d'exclusion (phrase courte) si la carte ne doit JAMAIS repartir seule ; '' sinon."""
    motif = ' '.join(str(reason or '').split())
    titre = ' '.join(str(titre or '').split())
    if ARRET_HUMAIN.search(motif) or ARRET_HUMAIN.search(titre):
        return 'arrêt humain'
    if atoi.verrou_securite(conn, card, verrous):
        return 'verrou de sécurité'
    if atoi.SECURITE.search(motif):
        return 'arrêt de sécurité'
    if _positif(motif, MACHINE) or _positif(titre, MACHINE):
        return 'mouvement machine'
    if atoi.depot_prouve(conn, card):
        return 'dépôt déjà prouvé'
    if _positif(motif, EFFET_EXTERNE):
        return 'effet externe déjà réalisé'
    for auteur, corps, _ in _commentaires(conn, card):
        if auteur == 'thibaud':
            if ARRET_HUMAIN.search(corps) or STOP_THIBAUD.search(corps):
                return 'arrêt humain'
            continue
        if _positif(corps, EFFET_EXTERNE):
            return 'effet externe déjà réalisé'
        if atoi.DEPOT_PREUVE.search(corps):
            return 'dépôt déjà prouvé'
    return ''


def dernier_commentaire(conn, card):
    """Dernier commentaire utile de la carte (hors nos propres commentaires), pour le point de reprise."""
    for auteur, corps, _ in _commentaires(conn, card, 20):
        if auteur == AUTEUR:
            continue
        t = ' '.join(str(corps or '').split())
        if t:
            return t[:EXTRAIT] + ('…' if len(t) > EXTRAIT else '')
    return ''


def analyser(conn, card, etat, verrous=None, maintenant=None):
    """Décide pour une carte : {'action': reprendre|alerter|rien, 'pourquoi', 'n', 'event', 'mode', 'titre', 'reason'}."""
    d = diagnostic(conn, card)
    out = {'carte': card, 'action': 'rien', 'pourquoi': '', 'n': 0, 'event': d.get('event'), 'mode': d.get('mode'),
           'titre': d.get('title') or '', 'reason': d.get('reason') or ''}
    if d['mode'] is None:
        return dict(out, pourquoi=d['why'])
    entree = (etat.get('cartes') or {}).get(card) or {}
    n = int(entree.get('n') or 0)
    faits = [int(x) for x in (entree.get('evenements') or []) if str(x).isdigit()]
    alertes = [int(x) for x in (entree.get('alertes') or []) if str(x).isdigit()]
    out['n'] = n
    if not BUDGET.search(d['reason'] or ''):
        return dict(out, pourquoi='blocage passager hors budget (délai, quota, worker…)')
    exclu = exclusion(conn, card, d['reason'], d['title'], verrous)
    if exclu:
        return dict(out, pourquoi=exclu)
    if int(d['event']) in faits:
        return dict(out, pourquoi='cette attente a déjà été reprise')
    if n >= MAX_REPRISES:
        if int(d['event']) in alertes:
            return dict(out, pourquoi='alerte déjà dite')
        return dict(out, action='alerter', pourquoi='%d reprises automatiques déjà faites' % n)
    return dict(out, action='reprendre', pourquoi='budget épuisé, reprise %d/%d' % (n + 1, MAX_REPRISES))


# -- écritures (transitions natives du noyau Hermes) ---------------------------------------------------------------
def _cli(*args):
    """Même chemin que `qcm._cli` : la vraie CLI `hermes kanban` (transitions natives, aucun UPDATE SQL)."""
    cmd = [config.HERMES_CLI, '-p', config.PROFILE_NAME, 'kanban'] + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout)[-200:])


def _triage(board, card, event):
    """Sortie du triage par `kanban_db.specify_triage_task` (même geste que `qcm_reprise_triage.py`), sans modèle."""
    env = {k: v for k, v in os.environ.items() if not k.startswith('HERMES_KANBAN') and k != 'HERMES_DELEGATED_CHILD_CONTEXT'}
    env.update(HERMES_HOME=str(config.PROFILE), PYTHONPATH=str(config.HERMES_SRC))
    r = subprocess.run([str(HERMES_PY), str(Path(__file__).resolve()), 'triage', str(atoi.db_path(board)), card, str(event)],
                       capture_output=True, text=True, timeout=40, env=env, cwd=str(Path(__file__).resolve().parent))
    if r.returncode:
        raise RuntimeError((r.stdout or r.stderr or 'triquage refusé')[-200:])


def commenter_reprise(n, dernier):
    t = ('Reprise automatique %d/%d (script sans modèle) : la carte s’est arrêtée sur son budget, pas sur une décision. '
         'Elle repart. Point de reprise = le dernier commentaire et le corps de la carte ; vérifie ce qui est déjà fait '
         'avant d’agir et ne recommence jamais un effet externe.' % (n, MAX_REPRISES))
    if dernier:
        t += ' Dernier commentaire : « %s »' % dernier
    return t


def texte_alerte(titre, n):
    return ('Alerte : la tâche « %s » s’est arrêtée %d fois sur son budget. Je ne la relance plus. '
            'Elle attend une reprise à la main dans Mission Control.' % (str(titre or '')[:80], n))


def _trier(board, card, event):
    """Sortie de triage réelle : revérifie l'état juste avant d'écrire, puis `specify_triage_task`."""
    from hermes_cli import kanban_db as kb
    from hermes_cli import kanban_db_connect as kbc
    conn = kbc.connect(Path(board))
    try:
        d = diagnostic(conn, card)
        if d['mode'] != 'triage' or int(d['event'] or 0) != int(event):
            print(json.dumps({'ok': False, 'error': 'état changé : ' + (d['why'] or 'autre événement')}))
            return 3
        if not kb.specify_triage_task(conn, card, author=AUTEUR):
            print(json.dumps({'ok': False, 'error': 'la carte a quitté le triage entre-temps'}))
            return 4
        row = conn.execute('select status from tasks where id=?', (card,)).fetchone()
        print(json.dumps({'ok': True, 'status': row[0]}))
        return 0
    finally:
        conn.close()


def passer(boards=('gona',), cli=None, triage=None, dry_run=False, maintenant=None):
    """Une passe complète. Rend {'reprises': [...], 'alertes': [...], 'rien': [...], 'erreurs': [...], 'alertes_texte': [...]}."""
    cli = cli or _cli
    triage = triage or _triage
    out = {'reprises': [], 'alertes': [], 'rien': [], 'erreurs': [], 'alertes_texte': []}
    conn_lock = atoi._verrou()
    with conn_lock:
        etat = _lire_etat()
        verrous = atoi._verrous()
        for board in boards:
            path = atoi.db_path(board)
            if not Path(path).is_file():
                continue
            try:
                with _ro(path) as conn:
                    rows = list(conn.execute("select id from tasks where status in ('blocked','triage') "
                                             "and block_kind='transient' order by priority desc, id"))
                    for r in rows:
                        card = r[0]
                        try:
                            a = analyser(conn, card, etat, verrous, maintenant)
                            if a['action'] == 'rien':
                                out['rien'].append({'carte': card, 'pourquoi': a['pourquoi']})
                                continue
                            if dry_run:
                                (out['reprises'] if a['action'] == 'reprendre' else out['alertes']).append(
                                    {'carte': card, 'simulation': True, 'pourquoi': a['pourquoi'], 'board': board})
                                continue
                            if a['action'] == 'reprendre':
                                n = a['n'] + 1
                                cli('--board', board, 'comment', card, '--author', AUTEUR, commenter_reprise(n, dernier_commentaire(conn, card)))
                                if a['mode'] == 'blocked':
                                    cli('--board', board, 'unblock', card, '--reason',
                                        'Reprise automatique %d/%d : budget épuisé (script sans modèle)' % (n, MAX_REPRISES))
                                else:
                                    triage(board, card, a['event'])
                                entree = etat['cartes'].setdefault(card, {})
                                entree['n'] = n
                                evs = [int(x) for x in (entree.get('evenements') or []) if str(x).isdigit()]
                                if int(a['event']) not in evs:
                                    evs.append(int(a['event']))
                                entree['evenements'] = evs[-10:]
                                entree['maj'] = time.time()
                                entree['board'] = board
                                if not _ecrire_etat(etat):
                                    raise RuntimeError('état non relu après écriture')
                                out['reprises'].append({'carte': card, 'n': n, 'mode': a['mode'], 'board': board,
                                                        'titre': a['titre'], 'pourquoi': a['pourquoi']})
                                _journaliser({'board': board, 'carte': card, 'verdict': 'reprise', 'n': n, 'mode': a['mode'],
                                              'titre': a['titre'][:120], 'pourquoi': a['pourquoi']})
                            else:
                                cli('--board', board, 'comment', card, '--author', AUTEUR,
                                    'Alerte de reprise automatique : la carte s’est arrêtée %d fois sur son budget. '
                                    'Le script ne la relance plus ; une reprise à la main est possible depuis Mission Control. '
                                    'Dernier motif : %s' % (a['n'], ' '.join(str(a['reason'] or '').split())[:400]))
                                entree = etat['cartes'].setdefault(card, {})
                                entree['n'] = int(entree.get('n') or a['n'])
                                al = [int(x) for x in (entree.get('alertes') or []) if str(x).isdigit()]
                                if int(a['event']) not in al:
                                    al.append(int(a['event']))
                                entree['alertes'] = al[-10:]
                                entree['maj'] = time.time()
                                if not _ecrire_etat(etat):
                                    raise RuntimeError('état non relu après écriture')
                                txt = texte_alerte(a['titre'], a['n'])
                                out['alertes'].append({'carte': card, 'n': a['n'], 'board': board, 'titre': a['titre']})
                                out['alertes_texte'].append(txt)
                                _journaliser({'board': board, 'carte': card, 'verdict': 'alerte', 'n': a['n'],
                                              'titre': a['titre'][:120]})
                        except Exception as e:   # une carte ne bloque pas la passe
                            out['erreurs'].append({'carte': card, 'erreur': str(e)[:200]})
                            _journaliser({'board': board, 'carte': card, 'verdict': 'erreur', 'erreur': str(e)[:200]})
            except sqlite3.Error as e:
                out['erreurs'].append({'board': board, 'erreur': str(e)[:200]})
        # Range les cartes finies (terminées ou disparues) : l'état ne garde que ce qui peut encore arrêter une carte.
        if not dry_run and etat.get('cartes'):
            garder = {}
            for card, entree in etat['cartes'].items():
                st = None
                try:
                    with _ro(atoi.db_path(entree.get('board') or boards[0])) as c:
                        row = c.execute('select status from tasks where id=?', (card,)).fetchone()
                        st = row[0] if row else None
                except sqlite3.Error:
                    continue
                if st in ('ready', 'running', 'blocked', 'triage', 'todo', 'review', 'scheduled'):
                    garder[card] = entree
            if set(garder) != set(etat['cartes']):
                etat['cartes'] = garder
                _ecrire_etat(etat)
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        argv = ['passer']
    cmd, args = argv[0], argv[1:]
    if cmd == 'triage':
        if len(args) != 3:
            print(json.dumps({'ok': False, 'error': 'usage : triage <db> <carte> <événement>'}))
            return 2
        return _trier(args[0], args[1], args[2])
    if cmd == 'passer':
        boards, dry = ('gona',), False
        i = 0
        while i < len(args):
            if args[i] == '--board' and i + 1 < len(args):
                boards = tuple(args[i + 1].split(','))
                i += 2
            elif args[i] == '--dry-run':
                dry = True
                i += 1
            else:
                i += 1
        r = passer(boards=boards, dry_run=dry)
        _journaliser({'verdict': 'passe', 'boards': list(boards), 'dry_run': dry, 'reprises': len(r['reprises']),
                      'alertes': len(r['alertes']), 'rien': len(r['rien']), 'erreurs': len(r['erreurs'])})
        for t in r['alertes_texte']:
            print(t)
        for e in r['erreurs']:
            sys.stderr.write(json.dumps(e, ensure_ascii=False) + '\n')
        return 1 if r['erreurs'] else 0
    if cmd == 'etat':
        print(json.dumps(_lire_etat(), ensure_ascii=False, indent=1))
        return 0
    sys.stderr.write('commande inconnue : %s\n' % cmd)
    return 2


if __name__ == '__main__':
    sys.exit(main())
