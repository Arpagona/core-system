"""Rapport complet dans chaque carte terminée (lisible sur mobile, sans accès aux fichiers).

Règle permanente de Thibaud : le rapport complet vit DANS la carte Kanban. Un fichier annexe ne suffit pas.

- écriture : le brief des tâches du chat demande le rapport complet dans `result` (tasks.py) ;
- filet : une carte `done` dont `result` est vide ou très court reçoit, EN AJOUT, un commentaire
  « RAPPORT COMPLET (copie de <chemin>) » avec le contenu de son rapport (.md/.txt des artifacts) ;
- lecture : `feed.card_report` s'appuie sur `find_report` (result > commentaire > fichier > résumé) ;
- rattrapage : `python3 report_net.py catchup [--apply]` passe sur les cartes déjà terminées.

Jamais d'écrasement ni de suppression : seul `hermes kanban comment` écrit, jamais un UPDATE de `result`.
Le texte copié est toujours passé par `redact()` et borné.
"""
import argparse
import json
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

MARKER = 'RAPPORT COMPLET'
SHORT_RESULT = 300          # en dessous : `result` n'est pas un rapport, c'est au mieux une conclusion
FILE_MAX = 2_000_000        # octets lus au plus dans un fichier de rapport
COMMENT_MAX = 50_000        # caractères copiés au plus dans un commentaire
AUTHOR = 'mc-rapport'
TEXT_SUFFIXES = ('.md', '.txt')
_MENTION = re.compile(r'(?:~|/home/[\w.-]+)/[^\s`"\'<>()\[\],;]+\.(?:md|txt)')
_BLOCKED_PARTS = ('/.ssh/', '/.gnupg/', '/.aws/', '/.config/', '/.env', 'token', 'secret', 'password', 'credential')


def _ro(path):
    return closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=5))


def _redact(text):
    try:
        from gateway_live import redact
        return redact(text)
    except ImportError:   # exécution isolée : jamais copier sans masquer
        return re.sub(r'(sk-[A-Za-z0-9_-]{16,}|gh[pos]_[A-Za-z0-9]{20,}|BEGIN [A-Z ]*PRIVATE KEY)', '[redacted]', text)


def _json(raw):
    try:
        obj = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return {}
    return obj if isinstance(obj, dict) else {}


def _home(home=None):
    return Path(home) if home else Path.home()


def short_path(path, home=None):
    p, h = str(path), str(_home(home))
    return '~' + p[len(h):] if p.startswith(h + '/') else p


def candidate_paths(payloads, texts=()):
    """Chemins de rapport possibles : artifacts des clôtures (dans l'ordre), puis chemins cités dans les textes."""
    out = []
    for payload in payloads:
        arts = _json(payload).get('artifacts')
        if isinstance(arts, list):
            out.extend(str(a) for a in arts if isinstance(a, str))
    for text in texts:
        out.extend(_MENTION.findall(str(text or '')))
    seen, uniq = set(), []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq


def _tier(path):
    low = path.lower()
    if low.endswith('.md') and '/reports/' in low:
        return 0
    if low.endswith('.txt') and '/reports/' in low:
        return 1
    if low.endswith('.md'):
        return 2
    return None


def _safe_file(path, home=None):
    """Fichier texte lisible, sous le dossier personnel, hors secrets ; None sinon."""
    try:
        p = Path(str(path).replace('~', str(_home(home)), 1) if str(path).startswith('~') else str(path)).resolve()
        h = _home(home).resolve()
        low = str(p).lower()
        if h not in p.parents or p.suffix.lower() not in TEXT_SUFFIXES or not p.is_file():
            return None
        if any(b in low for b in _BLOCKED_PARTS):
            return None
        return p
    except (OSError, RuntimeError, ValueError):
        return None


def read_report(path, home=None):
    p = _safe_file(path, home)
    if p is None:
        return None
    try:
        with open(p, 'rb') as f:
            raw = f.read(FILE_MAX)
        text = raw.decode('utf-8', 'replace').strip()
    except OSError:
        return None
    return text or None


def pick_report(paths, home=None):
    """(chemin affichable, texte) du meilleur rapport : reports/ d'abord (.md puis .txt), sinon le premier .md."""
    ranked = sorted(((t, i, p) for i, p in enumerate(paths) for t in [_tier(p)] if t is not None))
    for _t, _i, p in ranked:
        text = read_report(p, home)
        if text:
            return short_path(_safe_file(p, home) or p, home), text
    return None


def header(path):
    return '%s (copie de %s)' % (MARKER, path)


def comment_text(path, text):
    body = _redact(text)
    note = ''
    if len(body) > COMMENT_MAX:
        body, note = body[:COMMENT_MAX].rstrip(), '\n\n[… rapport tronqué à %d caractères ; suite dans le fichier source]' % COMMENT_MAX
    return header(path) + '\n\n' + body + note


def report_comment(conn, task_id):
    """Corps (sans l'entête) du dernier commentaire « RAPPORT COMPLET », ou ''."""
    try:
        rows = conn.execute('select body from task_comments where task_id=? order by id desc', (task_id,)).fetchall()
    except sqlite3.Error:
        return ''
    for (body,) in rows:
        body = str(body or '').strip()
        if body.upper().startswith(MARKER):
            _head, _sep, rest = body.partition('\n')
            return rest.strip() or ''
    return ''


def has_report_comment(conn, task_id):
    try:
        rows = conn.execute('select body from task_comments where task_id=?', (task_id,)).fetchall()
    except sqlite3.Error:
        return False
    return any(str(b[0] or '').lstrip().upper().startswith(MARKER) for b in rows)


def find_report(conn, card, home=None):
    """Rapport le plus complet disponible hors `result` : (texte, origine) ou ('', '').
    Ordre : commentaire « RAPPORT COMPLET » > contenu du fichier de rapport des artifacts."""
    text = report_comment(conn, card['id'])
    if text:
        return text, 'commentaire'
    try:
        payloads = [r[0] for r in conn.execute(
            "select payload from task_events where task_id=? and kind='completed' order by id desc", (card['id'],))]
    except sqlite3.Error:
        payloads = []
    picked = pick_report(candidate_paths(payloads, (card.get('result'),)), home)
    if picked:
        return _redact(picked[1])[:COMMENT_MAX], 'fichier'
    return '', ''


def completed_payloads(conn, task_id):
    try:
        return [r[0] for r in conn.execute(
            "select payload from task_events where task_id=? and kind='completed' order by id desc", (task_id,))]
    except sqlite3.Error:
        return []


def plan(conn, card, home=None):
    """Que faire pour cette carte ? dict(action='skip'|'copy', why|path+text)."""
    if card.get('status') != 'done':
        return {'action': 'skip', 'why': 'pas terminée'}
    result = str(card.get('result') or '').strip()
    if len(result) >= SHORT_RESULT:
        return {'action': 'skip', 'why': 'result déjà complet'}
    if has_report_comment(conn, card['id']):
        return {'action': 'skip', 'why': 'commentaire déjà présent'}
    payloads = completed_payloads(conn, card['id'])
    paths = candidate_paths(payloads, (card.get('result'), *[_json(p).get('summary') for p in payloads]))
    if not paths:
        return {'action': 'skip', 'why': 'aucun artifact texte'}
    picked = pick_report(paths, home)
    if not picked:
        return {'action': 'skip', 'why': 'fichier introuvable ou illisible'}
    path, text = picked
    if len(text) <= len(result):
        return {'action': 'skip', 'why': 'fichier plus court que result'}
    return {'action': 'copy', 'path': path, 'text': text}


class Writer:
    """Ajoute un commentaire via la CLI Hermes (seule voie d'écriture, jamais SQL)."""

    def __init__(self, cli, profile, runner=subprocess.run, env=None):
        import os
        self.cli, self.profile, self.runner = cli, profile, runner
        self.env = env if env is not None else {k: v for k, v in os.environ.items()
                                                if k not in ('HERMES_KANBAN_TASK', 'HERMES_KANBAN_WORKSPACE', 'HERMES_KANBAN_DB',
                                                             'HERMES_KANBAN_BOARD')}

    def __call__(self, board, task_id, text):
        cmd = [str(self.cli), '-p', self.profile, 'kanban', '--board', board, 'comment', '--author', AUTHOR,
               '--max-len', str(COMMENT_MAX + 1000), task_id, '--', text]
        r = self.runner(cmd, capture_output=True, text=True, timeout=60, check=False, env=self.env)
        if r.returncode:
            raise RuntimeError((r.stderr or r.stdout or 'refusé').strip()[:200])
        return True


def ensure(db_path, board, task_id, writer, home=None):
    """Filet à la clôture : copie le rapport en commentaire si besoin. Retourne la décision (dict)."""
    try:
        with _ro(db_path) as c:
            c.row_factory = sqlite3.Row
            row = c.execute('select * from tasks where id=?', (task_id,)).fetchone()
            if row is None:
                return {'action': 'skip', 'why': 'carte absente'}
            decision = plan(c, dict(row), home)
    except sqlite3.Error as e:
        return {'action': 'skip', 'why': 'lecture impossible (%s)' % e}
    if decision['action'] != 'copy':
        return decision
    try:
        writer(board, task_id, comment_text(decision['path'], decision['text']))
        decision['written'] = True
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        decision.update(action='skip', why='écriture refusée (%s)' % e)
    return decision


def catchup(boards, writer=None, home=None):
    """Rattrapage des cartes `done`. boards : [(nom, chemin)]. writer None = simulation. Retourne la liste des lignes."""
    rows = []
    for board, path in boards:
        if not Path(path).is_file():
            continue
        with _ro(path) as c:
            c.row_factory = sqlite3.Row
            cards = [dict(r) for r in c.execute("select * from tasks where status='done' order by completed_at")]
            todo = []
            for card in cards:
                d = plan(c, card, home)
                todo.append((card, d))
        for card, d in todo:
            line = {'board': board, 'id': card['id'], 'title': card.get('title') or '', 'result_len': len(str(card.get('result') or '')),
                    'action': d['action'], 'why': d.get('why', ''), 'path': d.get('path', ''), 'chars': len(d.get('text', ''))}
            if d['action'] == 'copy' and writer is not None:
                try:
                    writer(board, card['id'], comment_text(d['path'], d['text']))
                    line['action'] = 'written'
                except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                    line.update(action='error', why=str(e))
            rows.append(line)
    return rows


def main(argv=None):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import config
    ap = argparse.ArgumentParser(description='Rattrapage des rapports complets dans les cartes terminées')
    ap.add_argument('cmd', choices=['catchup'])
    ap.add_argument('--apply', action='store_true', help='écrire (sinon simulation)')
    ap.add_argument('--boards', default='default,gona')
    ap.add_argument('--json', help='fichier de sortie des lignes')
    a = ap.parse_args(argv)
    kb = Path.home() / '.hermes/kanban.db'   # board default ; indépendant de HERMES_KANBAN_DB (posé dans l'environnement d'un worker)
    root = kb.parent / 'kanban' / 'boards'
    boards = [(b, kb if b == 'default' else root / b / 'kanban.db') for b in a.boards.split(',')]
    writer = Writer(config.HERMES_CLI, config.PROFILE_NAME) if a.apply else None
    rows = catchup(boards, writer)
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    from collections import Counter
    for (board, action, why), n in sorted(Counter((r['board'], r['action'], r['why']) for r in rows).items()):
        print('%-8s %-8s %4d  %s' % (board, action, n, why))
    return 0


if __name__ == '__main__':
    sys.exit(main())
