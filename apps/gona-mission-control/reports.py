"""Comptes rendus automatiques : tout ce que GONA produit sans que Thibaud ait écrit (briefs, rapports de tâches
planifiées, alertes cron). Lecteur en lecture seule des exécutions Hermes (`cron/executions.db`) et de leurs sorties
(`cron/output/<job>/<date>.md`), copie idempotente dans la table `reports` de chat.db.

Règles :
- le classement se fait par PROVENANCE (une exécution cron livrée), jamais d'après le texte ;
- une exécution supprimée par [SILENT] (delivery_outcome != 'delivered') n'est jamais importée ;
- rien n'est envoyé à Telegram d'ici : le cron a déjà livré son message, un miroir ferait un doublon ;
- les entrées historiques sont importées une fois (seen=1, jamais montrées à l'agent) ; le fichier d'origine reste intact ;
- clé unique `cron:<id d'exécution>` : la même clé que l'alerte d'échec du fil vivant (feed.py), donc pas de doublon.
"""
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

from gateway_live import redact
import report_local_summary

TEXT_MAX = 30000
WINDOW_S = 2 * 86400        # fenêtre de relecture des exécutions récentes (idempotent grâce à la clé)
WAIT_FILE_S = 15 * 60       # une sortie pas encore écrite est attendue 15 min avant d'être déclarée perdue
SKIP_MARKERS = ('agent skipped', 'wakeAgent=false')
SCHEMA = """create table if not exists reports(
  key text primary key, ts real not null, kind text not null, job text, name text, state text, channel text,
  text text not null, ref text, seen integer not null default 1)"""
KINDS = ('brief', 'cron', 'cron_alert')
EMPTY_PREFIX = '(contenu non conservé'


def init(conn):
    conn.execute(SCHEMA)
    conn.execute('create index if not exists reports_ts on reports(ts)')


def _ts(iso):
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return None


def is_silent(text):
    """Même règle que le planificateur : [SILENT] seul, en première ou en dernière ligne = rien à livrer."""
    t = (text or '').strip()
    if not t:
        return True
    lines = [x.strip() for x in t.splitlines() if x.strip()]
    return bool(lines) and ('[SILENT]' in (lines[0], lines[-1]) or t in ('SILENT', 'NO_REPLY'))


def extract_response(raw):
    """Réponse livrée d'un fichier de sortie : après « ## Response » (agent) ou après le premier « --- » (script)."""
    m = re.search(r'^## Response\s*$', raw, re.M)
    if m:
        return raw[m.end():].strip()
    parts = re.split(r'^---\s*$', raw, maxsplit=1, flags=re.M)
    return parts[1].strip() if len(parts) == 2 else ''


def find_output(out_dir, job, started, finished):
    """Fichier de sortie de l'exécution : horodaté à la seconde, entre le lancement et la fin (+ marge)."""
    d = Path(out_dir) / job
    if not d.is_dir():
        return None
    fin = finished or started or 0
    lo, hi = (started or fin) - 3, fin + 5
    best = None
    for f in d.glob('*.md'):
        try:
            t = time.mktime(time.strptime(f.stem, '%Y-%m-%d_%H-%M-%S'))
        except ValueError:
            continue
        if lo <= t <= hi and (best is None or abs(t - fin) < abs(best[0] - fin)):   # le fichier est écrit à la fin de l'exécution
            best = (t, f)
    return best[1] if best else None


class Reports:
    def __init__(self, backend, cron_db, jobs_file, out_dir):
        self.be, self.cron_db, self.jobs_file, self.out_dir = backend, cron_db, jobs_file, out_dir

    def _jobs(self):
        try:
            data = json.loads(Path(self.jobs_file).read_text(encoding='utf-8'))
        except (OSError, ValueError, TypeError):
            return {}
        return {j.get('id'): j for j in (data.get('jobs') if isinstance(data, dict) else data) or [] if isinstance(j, dict)}

    @staticmethod
    def kind_of(job, failed):
        if failed:
            return 'cron_alert'
        return 'brief' if re.search(r'\bbrief\b', (job or {}).get('name') or '', re.I) else 'cron'

    def poll(self):
        """Importe les exécutions livrées pas encore copiées. Renvoie le nombre de lignes ajoutées."""
        if not self.cron_db or not Path(self.cron_db).is_file():
            return 0
        first = self.be.cursor('reports') is None
        now = time.time()
        try:
            with closing(sqlite3.connect(Path(self.cron_db).resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as c:
                c.row_factory = sqlite3.Row
                cols = {r['name'] for r in c.execute('pragma table_info(executions)')}
                if not {'delivery_outcome', 'finished_at', 'started_at'} <= cols:
                    return 0
                rows = c.execute("select id,job_id,status,started_at,finished_at,error,delivery_outcome from executions "
                                 "where delivery_outcome='delivered' order by finished_at").fetchall()
        except sqlite3.Error:
            return 0
        jobs = self._jobs()
        with self.be._db() as c:
            have = {r['key'] for r in c.execute('select key from reports')}
        new = []
        for r in rows:
            key = 'cron:' + r['id']
            fin = _ts(r['finished_at']) or now
            if key in have or (not first and now - fin > WINDOW_S):
                continue
            job = jobs.get(r['job_id']) or {}
            failed = r['status'] == 'failed'
            kind = self.kind_of(job, failed)
            channel = 'telegram' if str(job.get('deliver') or '').startswith('telegram') else 'local'
            text = ''
            if failed:
                text = '**❌ Tâche planifiée en échec** · %s\nCause : %s' % (job.get('name') or r['job_id'], (r['error'] or 'échec sans message').strip())
            else:
                f = find_output(self.out_dir, r['job_id'], _ts(r['started_at']), fin) if self.out_dir else None
                if f is None and not first and now - fin < WAIT_FILE_S:
                    continue          # la sortie arrive peu après la fin : on réessaie au prochain passage
                if f is None:
                    text = EMPTY_PREFIX + ' : fichier de sortie introuvable)'
                else:
                    try:
                        text = extract_response(f.read_text(encoding='utf-8', errors='replace'))
                    except OSError:
                        text = ''
                if is_silent(text) or any(m in text[:200] for m in SKIP_MARKERS):
                    kind, text = 'ignored', text[:200] or '(vide)'
            text = redact(text)[:TEXT_MAX]
            ref = {'type': 'cron', 'job': r['job_id'], 'execution': r['id']}
            new.append((key, fin, kind, r['job_id'], job.get('name') or r['job_id'], 'failed' if failed else 'done', channel,
                        text, json.dumps(ref), 1 if first else 0))
        added = 0
        with self.be._lock, self.be._db() as c:
            for row in new:
                n = c.execute('insert or ignore into reports(key,ts,kind,job,name,state,channel,text,ref,seen) '
                              'values(?,?,?,?,?,?,?,?,?,?)', row).rowcount
                if row[2] != 'ignored':
                    added += n
            if first:
                c.execute("insert or ignore into feed_cursors(k,v) values('reports',?)", (repr(now),))
        if added and not first:
            for row in new:
                if row[2] != 'ignored' and row[5] == 'done':
                    item = dict(ts=row[1], type=row[2], source=row[4], state=row[5])
                    report_local_summary.attach(item, row[0], row[7])
        if added:
            self.be.publish_active({'type': 'reports'})
        return added
