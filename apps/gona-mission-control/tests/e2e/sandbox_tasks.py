"""Banc isolé « fil vivant » + tâches de fond (T2) —  : Mission Control (backend api) + faux moteur + faux Kanban/state/cron jetables.
Usage : python3 sandbox_feed.py 8719 [port_controle]. Le port de contrôle (POST /ctl) simule les événements de fond :
  {"op":"event","task":"t_...","kind":"completed|blocked","payload":{...}} · {"op":"deleg_fail"} · {"op":"cron_fail"}
Le faux moteur répond « Réponse à : <message> » ; un message commençant par « cinq » fait 5 appels d'outils,
chacun précédé d'un texte intermédiaire. Aucune donnée réelle."""
import http.server, json, os, sqlite3, sys, tempfile, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
tmp = Path(tempfile.mkdtemp(prefix='mc-sandbox-feed-', dir=os.environ.get('TMPDIR')))
(tmp / 'token').write_text('sandbox-token')
prof = tmp / 'profile'; (prof / 'refonte/loop').mkdir(parents=True); (prof / 'cron').mkdir()
(prof / 'refonte/loop/kanban_map.json').write_text('{}')
(prof / 'cron/jobs.json').write_text(json.dumps({'jobs': [{'id': 'job_demo', 'name': 'Brief du matin (banc)'}]}))
KDB = tmp / 'kanban.db'
GDIR = tmp / 'kanban/boards/gona'; GDIR.mkdir(parents=True)
GDB = GDIR / 'kanban.db'
SCHEMA_K = ("""create table tasks(id text primary key, title text, body text, assignee text, status text, priority integer,
  created_by text, created_at integer, started_at integer, completed_at integer, tenant text, result text, block_kind text,
  workspace_kind text, workspace_path text, branch_name text, project_id text, claim_lock text, claim_expires integer,
  idempotency_key text, consecutive_failures integer, worker_pid integer, worker_started_at integer, last_failure_error text,
  max_runtime_seconds integer, last_heartbeat_at integer, current_run_id integer, skills text, session_id text, completion_contract text);
 create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);
 create table task_comments(id integer primary key, task_id text, author text, body text, created_at integer);
 create table task_links(parent_id text, child_id text);""")
for _p in (KDB, GDB):
    k = sqlite3.connect(_p); k.executescript(SCHEMA_K); k.commit(); k.close()
k = sqlite3.connect(KDB)
k.execute("insert into tasks(id,title,body,assignee,status,priority,created_at,tenant) values('t_0badc0de','Carte de test du banc','Corps de la carte de test.','gpt5','running',0,?, 'arpagona')", (int(time.time()),))
k.commit()
st = sqlite3.connect(prof / 'state.db')
st.executescript("create table sessions(id text primary key, parent_session_id text, estimated_cost_usd real, actual_cost_usd real);create table async_delegations(delegation_id text primary key, origin_session text, state text, dispatched_at real, completed_at real, result_json text, task_json text);")
st.commit()
cr = sqlite3.connect(prof / 'cron/executions.db')
cr.executescript("create table executions(id text primary key, job_id text, status text, error text, finished_at text);"); cr.commit()
os.environ.update(GONA_MC_BACKEND='api', GONA_MC_DATA_DIR=str(tmp), GONA_MC_TOKEN_FILE=str(tmp / 'token'), GONA_MC_PROFILE=str(prof),
                  GONA_MC_LEGACY_TOKEN_FILE=str(tmp / 'token'), GONA_MC_BRIDGE_KEY_FILE='', HERMES_KANBAN_DB=str(KDB), GONA_MC_LEGACY_URL='', GONA_MC_HERMES_CLI=str(ROOT / 'tests/e2e/fake_hermes.py'), FAKE_KDB=str(GDB), FAKE_LOG=str(tmp / 'cli.log'),
                  GONA_MC_PORT=str(sys.argv[1] if len(sys.argv) > 1 else 8719), GONA_MC_GROUP_S='4', GONA_MC_GROUP_MAX_S='20')


class Fake(http.server.BaseHTTPRequestHandler):
    runs = {}; n = 0; seen_inputs = []; instr = []
    def log_message(self, *a): pass
    def _json(self, o, code=200):
        b = json.dumps(o).encode(); self.send_response(code); self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))) or b'{}')
        if self.path == '/v1/runs':
            Fake.n += 1; rid = 'run_%d' % Fake.n
            Fake.runs[rid] = {'input': body.get('input', ''), 'status': 'running'}; Fake.seen_inputs.append(body.get('input', '')); Fake.instr.append(body.get('instructions') or '')
            return self._json({'run_id': rid})
        if self.path.endswith('/steer'):
            return self._json({'accepted': True})
        if self.path.endswith('/stop'):
            Fake.runs[self.path.split('/')[3]]['status'] = 'cancelled'; return self._json({'status': 'stopping'})
        self._json({}, 404)
    def do_GET(self):
        if self.path == '/__inputs': return self._json(Fake.seen_inputs)
        parts = self.path.split('/'); rid = parts[3] if len(parts) > 3 else ''; run = Fake.runs.get(rid)
        if run is None: return self._json({'error': 'inconnu'}, 404)
        if self.path.endswith('/events'):
            self.send_response(200); self.send_header('Content-Type', 'text/event-stream'); self.end_headers()
            def ev(o): self.wfile.write(('data: ' + json.dumps(o) + '\n\n').encode()); self.wfile.flush()
            n = 5 if run['input'].split('[Message de l\'utilisateur]')[-1].strip().startswith('cinq') else 1
            for i in range(n):
                ev({'event': 'message.delta', 'delta': 'Je vérifie l\'étape %d. ' % (i + 1)}); time.sleep(0.25)
                ev({'event': 'tool.started', 'tool': 'terminal', 'preview': 'étape %d' % (i + 1)}); time.sleep(0.3)
                ev({'event': 'tool.completed', 'tool': 'terminal'})
            import subprocess
            msg = run['input'].split('[Message de l\'utilisateur]')[-1].strip()
            if msg.startswith('lance:'):   # l'agent appelle l'outil de tâche de fond
                title = msg[6:].strip()
                r = subprocess.run([sys.executable, str(ROOT / 'mc_task.py'), 'start', '--title', title, '--done-when', 'Livrable écrit et vérifié', '--brief-file', '-'],
                                   input='Brief de ' + title, capture_output=True, text=True, env=dict(os.environ, GONA_MC_TOKEN_FILE=str(tmp / 'token')))
                run['input'] += '\n' + r.stdout
                out = 'Tâche lancée en fond. ' + r.stdout[:200]
            elif msg.startswith('route:'):   # message sans cible : l'agent route vers la carte citée
                tid, _, text = msg[6:].strip().partition(' ')
                r = subprocess.run([sys.executable, str(ROOT / 'mc_task.py'), 'reply', tid, '--text', text], capture_output=True, text=True,
                                   env=dict(os.environ, GONA_MC_TOKEN_FILE=str(tmp / 'token')))
                out = 'Transmis. ' + r.stdout[:200]
            else:
                out = 'Réponse finale unique : ' + run['input'].split('[Message de l\'utilisateur]')[-1].strip()[:120]
            for w in out.split(' '):
                ev({'event': 'message.delta', 'delta': w + ' '}); time.sleep(0.04)
            run['status'] = 'completed'; run['output'] = out
            return
        self._json({'status': run['status'], 'output': run.get('output', '')})


class Ctl(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = json.dumps(Fake.seen_inputs).encode(); self.send_response(200); self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))) or b'{}')
        now = time.time()
        if d['op'] == 'event':
            c = sqlite3.connect(GDB if d.get('board') == 'gona' else KDB)
            c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (d['task'], d['kind'], json.dumps(d.get('payload') or {}), int(now)))
            if d['kind'] == 'completed': c.execute("update tasks set status='done', result=? where id=?", (d.get('result', 'Résultat du banc.'), d['task']))
            c.commit(); c.close()
        elif d['op'] == 'card':   # l'agent d'une carte du board gona change son état : running | blocked | done
            c = sqlite3.connect(GDB); t = d['task']
            if d['status'] == 'running':
                c.execute("update tasks set status='running', worker_pid=?, current_run_id=17, last_heartbeat_at=? where id=?",
                          (None if d.get('nopid') else 123, int(now) - (600 if d.get('lost') else 0), t))
                c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (t, 'claimed', '{}', int(now)))
            elif d['status'] == 'triage':
                c.execute("update tasks set status='triage' where id=?", (t,))
            elif d['status'] == 'blocked':
                c.execute("update tasks set status='blocked', block_kind='needs_input' where id=?", (t,))
                c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (t, 'blocked', json.dumps({'reason': d.get('reason', 'Quelle option ?'), 'kind': 'needs_input'}), int(now)))
                qd = prof / 'refonte/qcm'; (qd / 'sets').mkdir(parents=True, exist_ok=True)
                lot = 'banc-' + t
                lp = qd / 'liens.json'
                try: liens = json.loads(lp.read_text())
                except (OSError, ValueError): liens = {}
                liens['carte:' + t] = {'cle': 'carte:' + t, 'lot': lot, 'carte': t, 'board': 'gona', 'etat': 'ouvert'}
                lp.write_text(json.dumps(liens))
                (qd / 'sets' / (lot + '.json')).write_text(json.dumps({'id': lot, 'items': [{'id': 'q1', 'question': d.get('reason', 'Quelle option ?')}]}))
            elif d['status'] == 'done':
                c.execute("update tasks set status='done', result=? where id=?", (d.get('result', 'Terminé.'), t))
                c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (t, 'completed', '{}', int(now)))
            c.commit(); c.close()
        elif d['op'] == 'plan':   # plan d'une carte du board gona (heartbeat MC_PLAN_V1), comme le worker
            c = sqlite3.connect(GDB); t = d['task']
            plan = {'steps': [{'label': l, 'done': bool(x)} for l, x in d.get('steps') or []], 'next': d.get('next') or ''}
            c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (t, 'heartbeat',
                      json.dumps({'note': 'MC_PLAN_V1 ' + json.dumps(plan, ensure_ascii=False)}, ensure_ascii=False), int(now)))
            c.commit(); c.close()
        elif d['op'] == 'proof':  # constat vérifié d'une carte (commentaire MC_PROOF_V1)
            c = sqlite3.connect(GDB); t = d['task']
            body = 'MC_PROOF_V1 ' + json.dumps({'step': d.get('step') or 1, 'refs': ['text:' + d.get('text', '')]}, ensure_ascii=False)
            c.execute('insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)',
                      (t, d.get('author') or 'gpt5', body, int(now)))
            c.commit(); c.close()
        elif d['op'] == 'refuse':  # clôture refusée par la garde de plan
            c = sqlite3.connect(GDB); t = d['task']
            c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (t, 'completion_blocked_plan',
                      json.dumps({'code': d.get('code') or 'proof_missing', 'done': d.get('done', 0), 'total': d.get('total', 0),
                                  'remaining': d.get('remaining') or []}), int(now)))
            c.commit(); c.close()
        elif d['op'] == 'cost':   # dépense de la session de la carte
            c = sqlite3.connect(GDB); sid = 'sess_' + d['task']
            c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (d['task'], 'owner_admitted', json.dumps({'session_id': sid}), int(now))); c.commit(); c.close()
            c = sqlite3.connect(prof / 'state.db'); c.execute('insert or replace into sessions values(?,?,?,?)', (sid, None, d['usd'], None)); c.commit(); c.close()
        elif d['op'] == 'deleg_fail':
            c = sqlite3.connect(prof / 'state.db')
            c.execute('insert into async_delegations values(?,?,?,?,?,?,?)', ('deleg_banc_%d' % now, 'o', 'error', now, now + 1,
                json.dumps({'results': [{'status': 'failed', 'summary': 'Modèle gpt-6.2-terra refusé par l\'abonnement'}]}), json.dumps({'goal': d.get('goal', 'Analyse volontairement en échec')})))
            c.commit(); c.close()
        elif d['op'] == 'cron_fail':
            c = sqlite3.connect(prof / 'cron/executions.db')
            c.execute('insert into executions values(?,?,?,?,?)', ('exec_%d' % (now * 1000), 'job_demo', 'failed', 'Script exited with code 1', 'x')); c.commit(); c.close()
        self.send_response(200); self.end_headers(); self.wfile.write(b'ok')


fake = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Fake); threading.Thread(target=fake.serve_forever, daemon=True).start()
os.environ['GONA_MC_HERMES_URL'] = 'http://127.0.0.1:%d' % fake.server_port
port = int(sys.argv[1]) if len(sys.argv) > 1 else 8719
ctl = http.server.ThreadingHTTPServer(('127.0.0.1', int(sys.argv[2]) if len(sys.argv) > 2 else port + 1), Ctl)
threading.Thread(target=ctl.serve_forever, daemon=True).start()
sys.path.insert(0, str(ROOT))
import server  # noqa: E402
srv = http.server.ThreadingHTTPServer(('127.0.0.1', port), server.Handler); srv.daemon_threads = True
print('sandbox prêt', port, 'contrôle', ctl.server_port, 'moteur', fake.server_port, tmp, flush=True)
srv.serve_forever()
