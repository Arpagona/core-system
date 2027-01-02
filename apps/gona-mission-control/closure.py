"""État de clôture d'une carte planifiée, relu dans le Kanban (lecture seule, jamais stocké).

Contrepartie d'affichage de la garde `plugins/arpagona-closure-gate` : la garde REFUSE la clôture d'un worker tant que
le plan du run final n'est pas complet et prouvé ; ce module dit ce qui est vrai à l'écran, y compris pour une carte
clôturée par un autre chemin (CLI ou tableau de bord, humain), pour une carte plus ancienne que la garde, ou quand un
refus vient d'être posé. Même règle de plan que Mission Control (`task_progress.normalize_plan`, dernier plan valide).

- `partial` : carte `done` dont le dernier plan n'est pas complet, ou n'a pas été publié par le run qui l'a clôturée.
  Jamais affichée comme « terminée » ni notifiée comme un succès.
  Si un commentaire marqueur `MC_CLOTURE_REGULARISEE {json}` posé APRÈS la clôture l'acquitte, le verdict reste `partial`
  (jamais réécrit, historique intact) mais `regularised` porte {by, reason, at, comment} : la carte n'est plus comptée
  ni mise en avant, sa fiche dit « clôture incomplète, régularisée par … ». Un marqueur antérieur à la dernière clôture
  ne vaut rien (nouvelle clôture partielle = non acquittée).
- `refused` : carte ouverte dont la dernière tentative de clôture a été refusée (`completion_blocked_plan`) et qui n'a
  pas publié de plan depuis ; l'action restante est dite à l'écran.
- `None` : carte sans plan et sans contrat MC_PLAN_V1 (compatibilité), ou clôture cohérente.
"""
import json
import sqlite3

from task_progress import normalize_plan

PLAN_MARK = 'MC_PLAN_V1 '
REGULARISED_MARK = 'MC_CLOTURE_REGULARISEE '
REFUSAL = 'completion_blocked_plan'
SHOWN_REMAINING = 4


def latest_plan(c, task):
    """Dernier plan valide : {'plan': {...}, 'event': id, 'run': run_id, 'at': ts} ou None (même choix que l'affichage)."""
    for row in c.execute("select id,run_id,payload,created_at from task_events where task_id=? and kind='heartbeat' order by id desc", (task,)):
        try:
            note = json.loads(row[2] or '{}').get('note')
            if not isinstance(note, str) or not note.startswith(PLAN_MARK) or len(note) > 10000:
                continue
            plan = normalize_plan(json.loads(note[len(PLAN_MARK):]))
        except (TypeError, ValueError, AttributeError):
            continue
        return {'plan': plan, 'event': row[0], 'run': row[1], 'at': row[3]}
    return None


def _remaining(plan):
    return [s['label'] for s in plan['steps'] if not s['done']]


def _list_text(items):
    shown = ', '.join(items[:SHOWN_REMAINING])
    return shown + (' …(+%d)' % (len(items) - SHOWN_REMAINING) if len(items) > SHOWN_REMAINING else '')


def regularisation(c, task):
    """Dernier marqueur d'acquittement valide posé après la dernière clôture : {by, reason, at, comment} ou None."""
    row = c.execute("select created_at from task_events where task_id=? and kind='completed' order by id desc limit 1", (task,)).fetchone()
    since = row[0] if row else 0
    try:
        comments = c.execute('select id,body,created_at from task_comments where task_id=? order by id desc', (task,)).fetchall()
    except sqlite3.Error:
        return None   # pas de table de commentaires : rien n'est acquitté
    for com in comments:
        body = str(com[1] or '').lstrip()
        if not body.startswith(REGULARISED_MARK) or com[2] < since:
            continue
        try:
            data = json.loads(body[len(REGULARISED_MARK):].split('\n', 1)[0])
        except ValueError:
            continue
        by = str(data.get('by') or '').strip() if isinstance(data, dict) else ''
        if not by:
            continue
        return {'by': by[:80], 'reason': str(data.get('reason') or '').strip()[:400], 'at': com[2], 'comment': com[0]}
    return None


def _closing_is_worker(c, run_id):
    """Vrai si le run qui a clôturé est un run worker (claim/pid) ; faux pour un coordinateur, une revue ou
    un humain (run sans worker). Table absente ou run inconnu : prudence, on garde le signalement."""
    if run_id is None:
        return True
    try:
        row = c.execute("select claim_lock, worker_pid from task_runs where id=?", (run_id,)).fetchone()
    except sqlite3.Error:
        return True
    if row is None:
        return True
    return bool(row[0] or row[1])


def closure(c, card):
    """card : ligne `tasks` (dict avec id, status, body). Renvoie None ou {'verdict', 'code', 'done', 'total', 'remaining', 'text'}."""
    task, status = card['id'], card.get('status')
    info = latest_plan(c, task)
    planned = info is not None or PLAN_MARK.strip() in str(card.get('body') or '')
    if status == 'done':
        if not planned:
            return None
        completed = c.execute("select run_id from task_events where task_id=? and kind='completed' order by id desc limit 1", (task,)).fetchone()
        crun = completed[0] if completed else None
        if info is None:
            return None   # aucun plan publié : rien à comparer (cartes antérieures à la garde, tâches courtes) ; la garde seule refuse
        remaining = _remaining(info['plan'])
        done, total = total_done(info['plan'])
        reg = None
        if remaining or (crun is not None and info['run'] != crun):
            reg = regularisation(c, task)
        if remaining:
            return _out('partial', 'plan_incomplete', done, total, remaining,
                        'Clôturée avec un plan à %d/%d. Reste : %s.' % (done, total, _list_text(remaining)), reg)
        if crun is not None and info['run'] != crun:
            # Un plan complet publié par le worker vaut aussi quand la carte est close par un coordinateur,
            # une revue ou un humain (run sans worker). Seule une clôture par un run worker sans plan propre
            # reste signalée « plan incomplet ».
            if not _closing_is_worker(c, crun):
                return None
            return _out('partial', 'stale_plan', done, total, [], 'Clôturée sans plan publié par le run final (le plan %d/%d date d’un autre essai).' % (done, total), reg)
        return None
    if status in ('running', 'blocked', 'review', 'ready', 'scheduled', 'todo', 'triage'):
        row = c.execute("select id,payload from task_events where task_id=? and kind=? order by id desc limit 1", (task, REFUSAL)).fetchone()
        if row is None or (info is not None and info['event'] > row[0]):
            return None
        try:
            p = json.loads(row[1] or '{}')
        except ValueError:
            p = {}
        p = p if isinstance(p, dict) else {}
        remaining = [str(x) for x in (p.get('remaining') or [])][:16]
        done, total = int(p.get('done') or 0), int(p.get('total') or 0)
        what = 'plan à %d/%d' % (done, total) if total else 'plan ou preuves manquants'
        text = 'Clôture refusée (%s).' % what
        if remaining:
            text += ' Reste : %s.' % _list_text(remaining)
        text += ' Action : faire le reste, puis republier le plan et joindre les preuves ; sinon poser la question ou demander une revue.'
        return _out('refused', str(p.get('code') or 'refused'), done, total, remaining, text)
    return None


def total_done(plan):
    return sum(1 for s in plan['steps'] if s['done']), len(plan['steps'])


def _out(verdict, code, done, total, remaining, text, regularised=None):
    if regularised:
        text = 'Clôture incomplète, régularisée par %s%s. Historique : %s' % (
            regularised['by'], (' (' + regularised['reason'] + ')') if regularised['reason'] else '', text)
    return {'regularised': regularised, 'verdict': verdict, 'code': code, 'done': done, 'total': total, 'remaining': remaining, 'text': text}
