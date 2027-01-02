"""Fil vivant : les travaux de fond arrivent dans le fil Mission Control, rattachés à leur source.

Lecteur en lecture seule des sources de Hermes (aucune écriture chez elles) :
- événements Kanban de chaque board (`task_events`) ;
- fins de `delegate_task` (`async_delegations` de state.db) ;
- échecs des tâches planifiées (`executions` de cron/executions.db).

Chaque source a un curseur persistant dans chat.db. Un message porte une clé de source unique
(`messages.source`) : même sans curseur, un événement ne peut pas être posté deux fois.
Le premier passage sur une source ne rejoue pas l'historique (curseur = position actuelle).
"""
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from closure import closure as closure_of
import atoi
import config
import report_images
import report_net
import report_plain
import report_summary
import report_local_summary
from gateway_live import redact

KANBAN_KINDS = ('completed', 'blocked', 'gave_up', 'crashed', 'timed_out')
KANBAN_FAILURE_KINDS = ('gave_up', 'crashed', 'timed_out')
SUMMARY_MAX = 180
CRON_REPEAT_S = 6 * 3600     # même échec du même job : un seul message par fenêtre


def _ro(path):
    return closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=5))


def _plain(line):
    """Retire la mise en forme markdown sans abîmer le texte : les tirets bas à l'intérieur d'un mot
    (/tmp/t2_c.txt, mon_identifiant) et les # de « PR #101 » restent ; seuls les marqueurs de titre/citation en
    tête de ligne, le gras, le code et les paires _italique_ (règle CommonMark) disparaissent."""
    line = re.sub(r'^[\s#>]+', '', line)
    line = re.sub(r'[*`]+', '', line)
    line = re.sub(r'(?<!\w)(_{1,2})(?=\S)([^_\n]*?\S)\1(?!\w)', r'\2', line)
    return line.strip()


def one_line(value, limit=SUMMARY_MAX):
    """Première ligne utile, sans secret, bornée."""
    for line in str(value or '').splitlines():
        line = _plain(line)
        if line:
            line = ' '.join(redact(line).split())
            return line if len(line) <= limit else line[:limit - 1].rstrip() + '…'
    return ''


def _json(raw):
    try:
        obj = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return {}
    return obj if isinstance(obj, dict) else {}


BRIEF_MAX = 6000
CONTENT_MAX = 60000


def plain_overrides():
    """Fiches de présentation des comptes rendus existants (texte en clair, question), hors carte."""
    path = os.environ.get('GONA_MC_EN_CLAIR_FILE') or str(config.PROFILE / 'refonte/reports/en-clair.json')
    return report_plain.load_overrides(path)


def card_report(path, task_id, home=None, media=None):
    """Compte rendu d'une carte terminée, lu EN DIRECT dans le Kanban (jamais figé à l'événement).

    Ordre : champ `result` (rapport complet) > commentaire « RAPPORT COMPLET » > fichier de rapport des artifacts
    (.md/.txt) > résumé de l'événement `completed` > résumé du dernier essai. Un `result` plus court que
    `report_net.SHORT_RESULT` n'est qu'une conclusion : un rapport plus long trouvé dans la carte passe devant.
    Jamais le brief (`body`) : il est rendu à part, secondaire. `state` : `result` (rapport complet, d'où qu'il vienne :
    voir `from`), `summary` (seulement un résumé de clôture a été enregistré) ou `absent` (rien d'exploitable).
    `media` : vidéos et images de la carte (`report_images.public_media`, sans chemin), à montrer EN TÊTE.
    `simple` : texte en clair (1–2 phrases de français courant) et question éventuelle ; les preuves et diagnostics
    restent dans `content`, jamais affichés par défaut.
    Rien n'est inventé : si aucun contenu n'existe, `content` reste vide."""
    out = {'state': 'absent', 'content': '', 'conclusion': '', 'brief': '', 'from': '', 'closure': None,
           'images': [], 'media': [], 'simple': {'result': '', 'question': None, 'source': 'none'}}
    if not path or not Path(path).is_file() or not task_id:
        return out
    extra, extra_from = '', ''
    try:
        with _ro(path) as c:
            c.row_factory = sqlite3.Row
            row = c.execute('select * from tasks where id=?', (task_id,)).fetchone()
            if row is None:
                return out
            card = dict(row)
            out['closure'] = closure_of(c, card)
            # médias portés par la carte (vidéo, images : pièces jointes, artifacts, textes) : affichés EN TÊTE, jamais par chemin
            result_txt = str(card.get('result') or '')
            found = report_images.card_media(c, task_id, result_txt, media, home)
            out['images'] = report_images.public([m for m in found if m['kind'] == 'image'], task_id, result_txt)
            out['media'] = report_images.public_media(found, task_id, result_txt)
            summary = ''
            for e in c.execute("select payload from task_events where task_id=? and kind='completed' order by id desc limit 5", (task_id,)):
                s = str(_json(e[0]).get('summary') or '').strip()
                if s:
                    summary = s
                    break
            origin = 'événement terminé'
            if not summary:
                try:
                    r = c.execute("select summary from task_runs where task_id=? and coalesce(summary,'')!='' order by id desc limit 1",
                                  (task_id,)).fetchone()
                except sqlite3.Error:
                    r = None
                if r:
                    summary, origin = str(r[0]).strip(), 'dernier essai'
            if card.get('status') == 'done':
                artifacts = report_net.candidate_paths(report_net.completed_payloads(c, task_id), (result_txt,))
                report_local_summary.attach(out, task_id, result_txt, artifacts)
            if len(str(card.get('result') or '').strip()) < report_net.SHORT_RESULT:
                extra, extra_from = report_net.find_report(c, card, home)
    except sqlite3.Error:
        return out
    result = str(card.get('result') or '').strip()
    out['brief'] = redact(str(card.get('body') or '').strip())[:BRIEF_MAX]
    if extra and len(extra) > len(result):
        # le rapport complet est dans la carte (commentaire) ou son fichier ; le `result` court devient la conclusion
        out.update(state='result', content=redact(extra)[:CONTENT_MAX], **{'from': extra_from})
        lead = result or summary
        if lead:
            out['conclusion'] = redact(lead)[:600]
    elif result:
        out.update(state='result', content=redact(result)[:CONTENT_MAX], **{'from': 'result'})
        # conclusion d'abord : si le rapport ne s'ouvre pas sur elle, le résumé de clôture la précède
        if summary and summary[:60].lower() not in result[:400].lower() and not result.lower().startswith('conclusion'):
            out['conclusion'] = redact(summary)[:600]
    elif summary:
        out.update(state='summary', content=redact(summary)[:CONTENT_MAX], **{'from': origin})
    out['a_retenir'] = report_summary.a_retenir(out['content'], out['conclusion'])
    out['simple'] = report_plain.build(out['content'], out['conclusion'], out['a_retenir'], plain_overrides(), task_id)
    return out

def failure_cause(payload):
    used, cap = payload.get('budget_used'), payload.get('budget_max')
    error = str(payload.get('error') or '')
    if type(used) is int and type(cap) is int and used >= cap > 0:
        return 'iterations', f'{used}/{cap} tours'
    match = re.match(r'^Iteration budget exhausted \(([0-9]+)/([0-9]+)\)', error)
    if match:
        return 'iterations', f'{match[1]}/{match[2]} tours'
    elapsed, limit = payload.get('elapsed_seconds'), payload.get('limit_seconds')
    if type(elapsed) is int and type(limit) is int and elapsed >= limit > 0:
        return 'deadline', f'{elapsed} s écoulées ; limite : {limit} s'
    match = re.fullmatch(r'elapsed ([0-9]+)s > limit ([0-9]+)s', error)
    if match:
        return 'deadline', f'{match[1]} s écoulées ; limite : {match[2]} s'
    return 'unknown', one_line(error)


def _failure_after_completion(conn, task, event_id):
    return bool(task and task['status'] == 'done' and conn.execute(
        "select 1 from task_events where task_id=? and kind='completed' and id<? limit 1",
        (task['id'], event_id)).fetchone())


def _sans_question(text):
    """Règle « À toi » (24/12/2026) : aucune question à Thibaud hors de l'onglet « À toi ». On retire les phrases
    interrogatives d'une notification ; la décision, elle, vit dans « À toi »."""
    return ' '.join(x.strip() for x in re.split(r'(?<=[?!.])\s+', str(text or '')) if x.strip() and not x.strip().endswith('?'))


def kanban_notice(board, task, kind, payload, event_id, closed=None):
    """Message court d'un événement Kanban, ou None si l'événement n'est pas terminal."""
    payload = _json(payload)
    title = one_line((task or {}).get('title') or 'Carte sans titre', 120)
    tid = (task or {}).get('id') or ''
    atoi_ref = False
    if kind == 'completed' and closed and closed.get('verdict') == 'partial' and not closed.get('regularised'):
        # Clôture venue d'un chemin sans la garde de plan (CLI, tableau de bord) : jamais annoncée comme un succès.
        state, head = 'waiting', '⚠️ Carte clôturée sans plan complet'
        detail = closed['text']
    elif kind == 'completed':
        state, head = 'done', '✅ Carte terminée'
        raw = str((task or {}).get('result') or '')
        plain = report_plain.build(raw, '', report_summary.a_retenir(raw, '')).get('result')
        detail = _sans_question(one_line(plain or raw or payload.get('summary')))
    elif kind == 'blocked':
        if payload.get('kind') == 'needs_input' or (task or {}).get('block_kind') == 'needs_input':
            # Source unique : une décision réellement ouverte dans « À toi ». Board Pilotage (default) : la carte
            # en attente EST listée dans « À décider » de l'onglet « À toi ». Board gona : un lot ouvert lié.
            ouvert = (board == 'default') or atoi.decision_ouverte(tid, board)
            if ouvert:
                state, head = 'waiting', '⏳ Décision dans À toi'
                detail = 'Décision ouverte dans « À toi »'    # statut neutre : la question n'est jamais recopiée ici
                atoi_ref = True
            else:
                state, head = 'blocked', '⛔ Carte bloquée'
                detail = _sans_question(one_line(payload.get('reason') or 'Contrôle interne, sans décision dans « À toi »'))
        else:
            state, head = 'blocked', '⛔ Carte bloquée'
            detail = _sans_question(one_line(payload.get('reason')))
    elif kind == 'gave_up':
        state, head = 'failed', '❌ Carte abandonnée'
        cause, detail = failure_cause(payload)
        if cause == 'iterations':
            detail = 'Limite de tours atteinte : ' + detail
        detail = detail or 'trop d’échecs consécutifs'
    elif kind == 'crashed':
        state, head = 'failed', '⚠️ Essai de carte échoué'
        detail = 'le worker s’est arrêté (code %s)' % payload.get('exit_code', '?')
    elif kind == 'timed_out':
        state = 'failed'
        cause, detail = failure_cause(payload)
        head = {'iterations': '⚠️ Limite de tours atteinte', 'deadline': '⚠️ Essai de carte hors délai',
                'unknown': '⚠️ Essai de carte interrompu'}[cause]
        detail = detail or 'cause non précisée'
    else:
        return None
    text = '**%s** · %s' % (head, title)
    if detail:
        text += '\n' + detail
    ref = {'type': 'kanban', 'task': tid, 'board': board, 'title': title, 'state': state}
    if atoi_ref:
        ref['atoi'] = True
    return {'source': 'kanban:%s:%s' % (board, event_id), 'text': text, 'state': state, 'ref': ref}


def delegation_notice(row):
    """Message court d'une fin de delegate_task (succès ou échec avec cause)."""
    result = _json(row['result_json'])
    task = _json(row['task_json'])
    results = [r for r in result.get('results') or [] if isinstance(r, dict)]
    goals = task.get('goals') if isinstance(task.get('goals'), list) else []
    goal = one_line(goals[0] if goals else task.get('goal'), 90) or 'délégation'
    failed = [r for r in results if r.get('status') not in ('completed', 'ok', 'success')]
    ok_state = row['state'] == 'completed' and not failed
    n = len(results) or 1
    if ok_state:
        state, head = 'done', '✅ Délégation terminée'
        detail = one_line((results[0] if results else {}).get('summary'))
    else:
        state, head = 'failed', '❌ Délégation en échec'
        cause = one_line((failed[0] if failed else {}).get('summary')) or one_line(result.get('error')) \
            or ('état « %s »' % row['state'])
        detail = 'Cause : ' + cause
    text = '**%s** · %s' % (head, goal)
    if detail:
        text += '\n' + detail
    return {'source': 'delegation:%s:%s' % (row['delegation_id'], row['state']), 'text': text, 'state': state,
            'ref': {'type': 'delegation', 'id': row['delegation_id'], 'state': state}}


def cron_notice(row, name):
    err = one_line(row['error']) or 'échec sans message'
    return {'source': 'cron:%s' % row['id'], 'state': 'failed',
            'text': '**❌ Tâche planifiée en échec** · %s\nCause : %s' % (one_line(name, 90), err),
            'ref': {'type': 'cron', 'job': row['job_id'], 'state': 'failed', 'sig': err[:80]}}


class Feed:
    def __init__(self, backend, kanban_dbs, state_db=None, cron_db=None, jobs_file=None):
        """kanban_dbs : callable -> [(nom_du_board, chemin)] ; les autres chemins peuvent être None."""
        self.be = backend
        self.kanban_dbs = kanban_dbs
        self.state_db = state_db
        self.cron_db = cron_db
        self.jobs_file = jobs_file
        self.report_writer = None   # report_net.Writer : filet « rapport complet dans la carte » (None = désactivé)
        self.reports = None   # reports.Reports : briefs et rapports cron livrés (onglet Comptes rendus)

    # -- sources -------------------------------------------------------------
    def failure_notice_text(self, source, ref, fallback):
        """Re-lire une ancienne notice d'échec sans modifier le journal (None = hors affichage)."""
        board, tid = ref.get('board'), ref.get('task')
        match = re.fullmatch(r'kanban:([^:]+):([0-9]{1,18})', source or '')
        if ref.get('state') != 'failed' or not match or match[1] != board or not tid:
            return fallback
        path = dict(self.kanban_dbs()).get(board)
        if not path:
            return fallback
        try:
            with _ro(path) as c:
                c.row_factory = sqlite3.Row
                c.execute('begin')
                event = c.execute('select id,kind,payload from task_events where id=? and task_id=?',
                                  (int(match[2]), tid)).fetchone()
                if event is None or event['kind'] not in KANBAN_FAILURE_KINDS:
                    return fallback
                task = c.execute('select id,title,status from tasks where id=?', (tid,)).fetchone()
                if _failure_after_completion(c, task, event['id']):
                    return None
                notice = kanban_notice(board, dict(task) if task else {'id': tid}, event['kind'],
                                       event['payload'], event['id'])
                return notice['text'] if notice is not None else fallback
        except (sqlite3.Error, OSError):
            return fallback

    def _kanban(self, notices, cursors):
        for board, path in self.kanban_dbs():
            if not Path(path).is_file():
                continue
            key = 'kanban:' + board
            try:
                with _ro(path) as c:
                    c.row_factory = sqlite3.Row
                    last = self.be.cursor(key)
                    c.execute('begin')   # même instantané pour le curseur, les événements et les clôtures
                    if last is None:   # première vue : pas de rejeu de l'historique
                        cursors[key] = str(c.execute('select coalesce(max(id),0) from task_events').fetchone()[0])
                        continue
                    marks = ','.join('?' * len(KANBAN_KINDS))
                    rows = c.execute('select id,task_id,kind,payload from task_events where id>? and kind in (%s) '
                                     'order by id limit 200' % marks, (int(last), *KANBAN_KINDS)).fetchall()
                    top = c.execute('select coalesce(max(id),0) from task_events').fetchone()[0]
                    linked = self.be.tasks.chat_linked() if getattr(self.be, 'tasks', None) else {}
                    for r in rows:
                        task = c.execute('select * from tasks where id=?', (r['task_id'],)).fetchone()
                        if r['kind'] in KANBAN_FAILURE_KINDS and _failure_after_completion(c, task, r['id']):
                            continue
                        if r['kind'] == 'blocked' and r['task_id'] in linked:
                            continue   # carte du chat : le blocage arrive par son jalon, dans son fil d'origine (tasks._milestones)
                        closed = closure_of(c, dict(task)) if task and r['kind'] == 'completed' else None
                        n = kanban_notice(board, dict(task) if task else {'id': r['task_id']}, r['kind'], r['payload'], r['id'], closed)
                        if r['kind'] == 'completed' and task:
                            text = dict(task).get('result') or ''
                            paths = report_net.candidate_paths([r['payload']], (text,))
                            report_local_summary.attach({}, r['task_id'], text, paths)
                        if n:
                            notices.append(n)
                    cursors[key] = str((rows[-1]['id'] if len(rows) == 200 else top))
                    done = sorted({r['task_id'] for r in rows if r['kind'] == 'completed'})
            except sqlite3.Error:
                continue
            self._safety_net(board, path, done)

    def _safety_net(self, board, path, task_ids):
        """Carte passée à done sans rapport complet : le rapport de ses artifacts est ajouté en commentaire.
        Jamais bloquant pour le fil : toute erreur est ignorée (le rattrapage `report_net.py catchup` reprend)."""
        if not self.report_writer:
            return
        for tid in task_ids:
            try:
                report_net.ensure(path, board, tid, self.report_writer)
            except Exception:   # noqa: BLE001 — le filet ne doit jamais casser la lecture des événements
                continue

    def _delegations(self, notices, cursors):
        if not self.state_db or not Path(self.state_db).is_file():
            return
        key = 'delegations'
        try:
            with _ro(self.state_db) as c:
                c.row_factory = sqlite3.Row
                last = self.be.cursor(key)
                if last is None:
                    cursors[key] = repr(time.time())
                    return
                rows = c.execute("select * from async_delegations where completed_at>? and state!='running' "
                                 "order by completed_at limit 100", (float(last),)).fetchall()
                for r in rows:
                    notices.append(delegation_notice(r))
                if rows:
                    cursors[key] = repr(rows[-1]['completed_at'])
        except sqlite3.Error:
            return

    def _cron(self, notices, cursors):
        if not self.cron_db or not Path(self.cron_db).is_file():
            return
        key = 'cron'
        try:
            names = {}
            if self.jobs_file and Path(self.jobs_file).is_file():
                jobs = json.loads(Path(self.jobs_file).read_text(encoding='utf-8'))
                names = {j.get('id'): j.get('name') for j in (jobs.get('jobs') if isinstance(jobs, dict) else jobs) or []
                         if isinstance(j, dict)}
            with _ro(self.cron_db) as c:
                c.row_factory = sqlite3.Row
                last = self.be.cursor(key)
                top = c.execute('select coalesce(max(rowid),0) from executions').fetchone()[0]
                if last is None:
                    cursors[key] = str(top)
                    return
                rows = c.execute("select rowid rid,* from executions where rowid>? and status='failed' order by rowid limit 100",
                                 (int(last),)).fetchall()
                now = time.time()
                seen = {}
                for r in rows:
                    n = cron_notice(r, names.get(r['job_id']) or r['job_id'])
                    sig = (r['job_id'], n['ref']['sig'])
                    if sig in seen or self.be.recent_cron_failure(r['job_id'], n['ref']['sig'], now - CRON_REPEAT_S):
                        continue
                    seen[sig] = 1
                    notices.append(n)
                cursors[key] = str(rows[-1]['rid'] if len(rows) == 100 else top)
        except (sqlite3.Error, ValueError, OSError):
            return

    # -- passage -------------------------------------------------------------
    def poll_once(self):
        """Lit les sources, poste les nouveaux messages et avance les curseurs en une transaction."""
        notices, cursors = [], {}
        self._kanban(notices, cursors)
        self._delegations(notices, cursors)
        self._cron(notices, cursors)
        n = self.be.commit_feed(notices, cursors)
        if self.reports:
            try:
                self.reports.poll()
            except Exception:
                pass          # un échec de lecture des rapports ne bloque jamais le fil vivant
        return n
