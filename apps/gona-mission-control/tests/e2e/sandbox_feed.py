"""Banc isolé « fil vivant » : Mission Control (backend api) + faux moteur + faux Kanban/state/cron jetables.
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
(prof / 'cron/jobs.json').write_text(json.dumps({'jobs': [{'id': 'job_demo', 'name': 'Rapport planifié (banc)', 'deliver': 'local'},
                                                                  {'id': 'job_brief', 'name': 'GONA — brief du jour (banc)', 'deliver': 'telegram:1'}]}))
KDB = tmp / 'kanban.db'
k = sqlite3.connect(KDB)
k.executescript("""create table tasks(id text primary key, title text, body text, assignee text, status text, priority integer,
  created_by text, created_at integer, started_at integer, completed_at integer, tenant text, result text, block_kind text,
  workspace_kind text, workspace_path text, branch_name text, project_id text, claim_lock text, claim_expires integer,
  idempotency_key text, consecutive_failures integer, worker_pid integer, worker_started_at integer, last_failure_error text,
  max_runtime_seconds integer, last_heartbeat_at integer, current_run_id integer, skills text, session_id text, completion_contract text);
 create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);
 create table task_comments(id integer primary key, task_id text, author text, body text, created_at integer);
 create table task_links(parent_id text, child_id text);""")
k.execute("insert into tasks(id,title,body,assignee,status,priority,created_at,tenant) values('t_0badc0de','Carte de test du banc','Corps de la carte de test.','gpt5','running',0,?, 'arpagona')", (int(time.time()),))
k.commit()
st = sqlite3.connect(prof / 'state.db')
st.executescript("create table async_delegations(delegation_id text primary key, origin_session text, state text, dispatched_at real, completed_at real, result_json text, task_json text);")
st.commit()
cr = sqlite3.connect(prof / 'cron/executions.db')
cr.executescript("create table executions(id text primary key, job_id text, source text, status text, started_at text, finished_at text, error text, delivery_outcome text);"); cr.commit()
(prof / 'cron/output').mkdir()
(prof / 'scripts').mkdir(); (prof / 'scripts/ask.py').write_text('print("0 question(s) ouverte(s).")\n')   # questions GONA : aucune (jamais les vraies)
os.environ.update(GONA_MC_BACKEND='api', GONA_MC_DATA_DIR=str(tmp), GONA_MC_TOKEN_FILE=str(tmp / 'token'), GONA_MC_PROFILE=str(prof),
                  GONA_MC_LEGACY_TOKEN_FILE=str(tmp / 'token'), GONA_MC_BRIDGE_KEY_FILE='', HERMES_KANBAN_DB=str(KDB), GONA_MC_LEGACY_URL='')


class Fake(http.server.BaseHTTPRequestHandler):
    runs = {}; n = 0; seen_inputs = []
    def log_message(self, *a): pass
    def _json(self, o, code=200):
        b = json.dumps(o).encode(); self.send_response(code); self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))) or b'{}')
        if self.path == '/v1/runs':
            Fake.n += 1; rid = 'run_%d' % Fake.n
            Fake.runs[rid] = {'input': body.get('input', ''), 'status': 'running'}; Fake.seen_inputs.append(body.get('input', ''))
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
            c = sqlite3.connect(KDB)
            c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (d['task'], d['kind'], json.dumps(d.get('payload') or {}), int(now)))
            if d['kind'] == 'completed': c.execute("update tasks set status='done', result=? where id=?", (d.get('result', 'Résultat du banc.'), d['task']))
            c.commit(); c.close()
        elif d['op'] == 'card':   # carte terminée synthétique : titre, brief, résultat (peut être vide), résumé de clôture
            c = sqlite3.connect(KDB)
            c.execute("insert into tasks(id,title,body,assignee,status,priority,created_at,completed_at,tenant,result) values(?,?,?,?,'done',0,?,?,'arpagona',?)",
                      (d['id'], d['title'], d.get('body', 'Brief de test.'), 'gpt5', int(now) - 60, int(now), d.get('result', '')))
            c.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (d['id'], 'completed', json.dumps({'summary': d.get('summary', '')}), int(now)))
            c.commit(); c.close()
        elif d['op'] == 'deleg_fail':
            c = sqlite3.connect(prof / 'state.db')
            c.execute('insert into async_delegations values(?,?,?,?,?,?,?)', ('deleg_banc_%d' % now, 'o', 'error', now, now + 1,
                json.dumps({'results': [{'status': 'failed', 'summary': 'Modèle gpt-6.2-terra refusé par l\'abonnement'}]}), json.dumps({'goal': d.get('goal', 'Analyse volontairement en échec')})))
            c.commit(); c.close()
        elif d['op'] == 'cron_fail':
            c = sqlite3.connect(prof / 'cron/executions.db')
            iso = time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime(now))
            c.execute('insert into executions(id,job_id,source,status,started_at,finished_at,error,delivery_outcome) values(?,?,?,?,?,?,?,?)',
                      ('exec_%d' % (now * 1000), 'job_demo', 'builtin', 'failed', iso, iso, 'Script exited with code 1', 'delivered')); c.commit(); c.close()
        elif d['op'] in ('cron_report', 'cron_silent'):   # vrai chemin : exécution + fichier de sortie « ## Response »
            job = d.get('job', 'job_brief'); iso = time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime(now))
            body = '[SILENT]' if d['op'] == 'cron_silent' else d.get('text', 'Brief du banc : tout est calme.')
            out = prof / 'cron/output' / job; out.mkdir(exist_ok=True)
            (out / (time.strftime('%Y-%m-%d_%H-%M-%S', time.localtime(now)) + '.md')).write_text('# Cron Job: banc\n\n## Prompt\n\nsecret-prompt-du-banc\n\n**Response Characters:** %d\n## Response\n\n%s\n' % (len(body), body))
            c = sqlite3.connect(prof / 'cron/executions.db')
            c.execute('insert into executions(id,job_id,source,status,started_at,finished_at,error,delivery_outcome) values(?,?,?,?,?,?,?,?)',
                      ('exec_%d' % (now * 1000), job, 'builtin', 'completed', iso, iso, None, 'suppressed' if d['op'] == 'cron_silent' else 'delivered')); c.commit(); c.close()
        elif d['op'] == 'assistant':   # réponse de GONA déjà écrite dans le fil (alertes Android) : origin mc|tg, live 0|1, state done|failed|running
            sub = 'sb_%d' % (now * 1000)
            with server.API._db() as c:
                cid = server.API.active_id()
                c.execute('insert into submissions(submission,conv,text,created,state,origin,live) values(?,?,?,?,?,?,?)',
                          (sub, cid, 'question du banc', now - 1, d.get('state', 'done'), d.get('origin', 'mc'), int(d.get('live', 0))))
                c.execute('insert into messages(conv,role,text,ts,submission,source) values(?,?,?,?,?,?)', (cid, 'assistant', d['text'], now, sub, d.get('source')))
        elif d['op'] == 'user':   # message de Thibaud (ne doit jamais alerter)
            with server.API._db() as c:
                c.execute('insert into messages(conv,role,text,ts,submission) values(?,?,?,?,?)', (server.API.active_id(), 'user', d['text'], now, 'sbu_%d' % (now * 1000)))
        elif d['op'] == 'qcm':    # nouveau lot « À toi » synthétique
            qd = Path(os.environ['GONA_QCM_DIR']) / 'sets'; qd.mkdir(parents=True, exist_ok=True)
            (qd / (d['id'] + '.json')).write_text(json.dumps({'id': d['id'], 'titre': d.get('titre', 'Lot du banc'), 'card': 't_aaaaaaaa', 'board': 'gona', 'items': [
                {'id': 'q-%d' % i, 'ordre': i, 'question': 'Question synthétique %d ?' % i, 'duree': '5 s',
                 'choices': [{'id': 'oui', 'label': 'Oui', 'reco': True}, {'id': 'non', 'label': 'Non'}]} for i in range(1, d.get('n', 2) + 1)]}))
        elif d['op'] == 'cookie':
            self.send_response(200); self.end_headers(); self.wfile.write(server.COOKIE.encode()); return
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
