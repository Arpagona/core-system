import json, os, sqlite3, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backend_api, feed

KANBAN = """create table tasks(id text primary key, title text, result text, block_kind text, status text);
create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);"""
STATE = """create table async_delegations(delegation_id text primary key, origin_session text, state text, dispatched_at real,
  completed_at real, result_json text, task_json text);"""
CRON = """create table executions(id text primary key, job_id text, status text, error text, finished_at text);"""


class Stub:
    """Faux moteur : mémorise ce que l'agent reçoit, répond tout de suite."""
    def __init__(self): self.inputs = []; self.n = 0
    def start_run(self, text, session, key, **kw): self.inputs.append(text); self.n += 1; return 'run_%d' % self.n
    def events(self, rid): return iter(())
    def status(self, rid): return {'status': 'completed', 'output': 'ok'}


def db(path, ddl):
    c = sqlite3.connect(path); c.executescript(ddl); c.commit(); return c


class FeedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = Path(self.tmp.name)
        self.kb, self.st, self.cr = t / 'kanban.db', t / 'state.db', t / 'executions.db'
        self.k = db(self.kb, KANBAN); self.s = db(self.st, STATE); self.c = db(self.cr, CRON)
        (t / 'jobs.json').write_text(json.dumps({'jobs': [{'id': 'job1', 'name': 'Brief du jour'}]}))
        self.jobs = t / 'jobs.json'; self.chat = t / 'chat.db'; self.stub = Stub()
        self.start()

    def start(self):
        self.be = backend_api.ApiBackend(self.chat, self.stub, 'gpt5')
        self.feed = feed.Feed(self.be, lambda: [('default', self.kb)], self.st, self.cr, self.jobs)
        self.be.kanban_failure_reader = self.feed.failure_notice_text

    def tearDown(self): self.tmp.cleanup()

    def notices(self):
        """Toutes les notices stockées (le fil n'affiche plus que celles qui demandent une décision : voir ChatVsReports)."""
        with self.be._db() as c:
            rows = c.execute("select text,ts,kind,ref from messages where role='notice' order by id").fetchall()
        return [{'role': 'notice', 'text': r['text'], 'ts': r['ts'], 'kind': r['kind'], 'ref': json.loads(r['ref'] or '{}')} for r in rows]

    def event(self, task, kind, payload, run_id=None):
        self.k.execute('insert or ignore into tasks(id,title,result,block_kind,status) values(?,?,?,?,?)',
                       (task, 'Carte de test', 'Résultat vérifié.\nDétail.', None, 'ready'))
        if kind == 'completed':
            self.k.execute("update tasks set status='done' where id=?", (task,))
        cur = self.k.execute('insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)',
                             (task, run_id, kind, json.dumps(payload), int(time.time())))
        self.k.commit()
        return cur.lastrowid

    def test_iterations_and_wall_clock_are_distinct(self):
        self.feed.poll_once()
        self.event('budget', 'timed_out', {'error': 'Iteration budget exhausted (90/90) — task could not complete within the allowed iterations'})
        self.event('typed', 'timed_out', {'budget_used': 90, 'budget_max': 90})
        self.event('deadline', 'timed_out', {'elapsed_seconds': 3610, 'limit_seconds': 3600})
        self.event('unknown', 'timed_out', {})
        self.assertEqual(self.feed.poll_once(), 4)
        texts = [n['text'] for n in self.notices()]
        for text in texts[:2]:
            self.assertIn('90/90 tours', text)
            self.assertNotIn('hors délai', text)
        self.assertIn('3600 s', texts[2])
        self.assertIn('hors délai', texts[2])
        self.assertIn('cause non précisée', texts[3])
        self.assertNotIn('hors délai', texts[3])

    def test_post_completion_failure_not_published_or_replayed(self):
        self.feed.poll_once()
        self.event('t_done', 'timed_out', {'elapsed_seconds': 61, 'limit_seconds': 60}, run_id=1)
        self.event('t_done', 'completed', {}, run_id=2)
        late = self.event('t_done', 'timed_out', {'budget_used': 90, 'budget_max': 90})
        self.assertEqual(self.feed.poll_once(), 2)
        self.assertEqual(self.feed.poll_once(), 0)
        self.assertEqual(self.k.execute('select kind from task_events where id=?', (late,)).fetchone()[0], 'timed_out')
        # Simuler la notice déjà publiée par l'ancienne version, sans effacer l'audit.
        self.be.commit_feed([{'source': f'kanban:default:{late}', 'text': 'ancienne alerte',
                              'ref': {'type': 'kanban', 'task': 't_done', 'board': 'default', 'state': 'failed'}}], {})
        self.assertEqual(len(self.notices()), 3)
        self.assertEqual(len(self.be.reports_list()['items']), 2)
        with self.be._db() as c:
            digest, _ = self.be._notices_for_agent(c)
        self.assertNotIn('ancienne alerte', digest)
        self.assertIn('hors délai', digest)

    def test_first_pass_does_not_replay_history(self):
        self.event('t_00000001', 'completed', {})
        self.assertEqual(self.feed.poll_once(), 0)
        self.assertEqual(self.notices(), [])

    def test_done_then_blocked_two_messages_no_duplicate_after_restart(self):
        self.feed.poll_once()
        self.event('t_aaaaaaaa', 'completed', {})
        self.event('t_aaaaaaaa', 'blocked', {'reason': 'Besoin de ta décision sur le prix.', 'kind': 'needs_input'})
        self.assertEqual(self.feed.poll_once(), 2)
        got = self.notices()
        self.assertEqual(len(got), 2)
        self.assertIn('terminée', got[0]['text']); self.assertIn('Carte de test', got[0]['text'])
        self.assertNotIn('t_aaaaaaaa', got[0]['text'])   # règle 24/12 : aucun identifiant technique affiché dans le fil
        self.assertEqual(got[0]['ref'], {'type': 'kanban', 'task': 't_aaaaaaaa', 'board': 'default', 'title': 'Carte de test', 'state': 'done'})
        self.assertIn('Décision ouverte dans « À toi »', got[1]['text']); self.assertNotIn('question', got[1]['text']); self.assertEqual((got[1]['ref']['state'], got[1]['ref']['atoi']), ('waiting', True))
        self.assertNotIn('attend', got[1]['text'].lower())
        self.start()                       # redémarrage du service
        self.assertEqual(self.feed.poll_once(), 0)
        self.assertEqual(len(self.notices()), 2)
        with self.be._db() as c:           # même curseur perdu : la clé de source empêche le doublon
            c.execute('delete from feed_cursors'); 
        self.feed.poll_once()              # recréation du curseur à la position actuelle, sans rejeu
        self.assertEqual(len(self.notices()), 2)

    def test_lost_cursor_cannot_duplicate(self):
        self.feed.poll_once(); self.event('t_bbbbbbbb', 'gave_up', {'error': 'worker mort'})
        self.feed.poll_once()
        with self.be._db() as c:
            c.execute("update feed_cursors set v='0' where k='kanban:default'")
        self.feed.poll_once()
        self.assertEqual(len(self.notices()), 1)

    def test_blocked_of_a_chat_card_is_left_to_its_milestone(self):
        class Linked:
            def chat_linked(self): return {'t_linked': 'conv-1'}
        self.feed.poll_once()
        self.be.tasks = Linked()
        self.event('t_linked', 'blocked', {'kind': 'transient', 'reason': 'Budget de tour épuisé.'})
        self.event('t_other', 'blocked', {'kind': 'transient', 'reason': 'Budget de tour épuisé.'})
        self.assertEqual(self.feed.poll_once(), 1)   # seule la carte hors chat reçoit la notice du Feed
        self.assertEqual(self.notices()[0]['ref']['task'], 't_other')

    def test_blocked_plain_and_failure_kinds(self):
        self.feed.poll_once()
        self.event('t_cccccccc', 'blocked', {'reason': 'Accès refusé', 'kind': 'capability'})
        self.event('t_cccccccc', 'timed_out', {'elapsed_seconds': 91, 'limit_seconds': 90})
        self.event('t_cccccccc', 'heartbeat', {})         # bruit : ignoré
        self.feed.poll_once()
        texts = [n['text'] for n in self.notices()]
        self.assertEqual(len(texts), 2)
        self.assertIn('bloquée', texts[0]); self.assertIn('hors délai', texts[1])

    def test_underscores_in_names_survive_but_emphasis_is_stripped(self):
        self.assertEqual(feed.one_line('/tmp/t2_c.txt et mon_id_x, PR #101'), '/tmp/t2_c.txt et mon_id_x, PR #101')
        self.assertEqual(feed.one_line('**gras** _italique_ `code`'), 'gras italique code')
        self.assertEqual(feed.one_line('## Titre'), 'Titre')

    def test_secrets_are_redacted(self):
        self.feed.poll_once()
        self.event('t_dddddddd', 'blocked', {'reason': 'clé api_key=sk-abcdefghijklmnop1234 refusée'})
        self.feed.poll_once()
        self.assertNotIn('sk-abcdefghijklmnop1234', self.notices()[0]['text'])

    def test_delegation_failure_reports_cause_and_success(self):
        self.feed.poll_once()
        now = time.time()
        self.s.execute('insert into async_delegations values(?,?,?,?,?,?,?)', ('deleg_fail', 'o', 'error', now, now + 1,
            json.dumps({'results': [{'status': 'failed', 'summary': 'Subscription rejected the model gpt-6.2-terra'}]}),
            json.dumps({'goal': 'Analyser le code'})))
        self.s.execute('insert into async_delegations values(?,?,?,?,?,?,?)', ('deleg_ok', 'o', 'completed', now, now + 2,
            json.dumps({'results': [{'status': 'completed', 'summary': 'PASS — tout est cohérent'}]}), json.dumps({'goal': 'Vérifier'})))
        self.s.execute("insert into async_delegations values('deleg_run','o','running',?,NULL,NULL,'{}')", (now,)); self.s.commit()
        self.assertEqual(self.feed.poll_once(), 2)
        a, b = self.notices()
        self.assertIn('en échec', a['text']); self.assertIn('Cause : Subscription rejected', a['text']); self.assertEqual(a['ref']['state'], 'failed')
        self.assertIn('terminée', b['text']); self.assertIn('PASS', b['text'])
        self.assertEqual(self.feed.poll_once(), 0)

    def test_cron_failure_once_per_window(self):
        self.feed.poll_once()
        for i in (1, 2):
            self.c.execute('insert into executions values(?,?,?,?,?)', ('e%d' % i, 'job1', 'failed', 'Script exited with code 1', 'x'))
        self.c.execute('insert into executions values(?,?,?,?,?)', ('e3', 'job1', 'completed', None, 'x')); self.c.commit()
        self.assertEqual(self.feed.poll_once(), 1)
        n = self.notices()[0]
        self.assertIn('Brief du jour', n['text']); self.assertIn('code 1', n['text'])
        self.c.execute('insert into executions values(?,?,?,?,?)', ('e4', 'job1', 'failed', 'Script exited with code 1', 'x')); self.c.commit()
        self.assertEqual(self.feed.poll_once(), 0)    # même échec du même job : pas de répétition

    def test_next_agent_turn_sees_reports_once(self):
        self.feed.poll_once(); self.event('t_eeeeeeee', 'completed', {}); self.feed.poll_once()
        sid = self.be.active_id()
        self.be.send(sid, 'Alors ?', 'sub-1')
        deadline = time.time() + 5
        while not self.stub.inputs and time.time() < deadline: time.sleep(0.05)
        self.assertIn('Carte de test', self.stub.inputs[0]); self.assertIn('Alors ?', self.stub.inputs[0])
        self.assertTrue(self.stub.inputs[0].rstrip().endswith('Alors ?'))
        self.assertEqual(self.be.messages(sid)['messages'][0]['role'], 'user')   # le compte rendu est dans l'onglet, pas dans le fil
        self.assertEqual(self.be.reports_list()['items'][0]['task'], 't_eeeeeeee')
        while self.be.reply(sid, 'sub-1')['state'] != 'ready': time.sleep(0.05)
        self.be.send(sid, 'Merci', 'sub-2')
        deadline = time.time() + 5
        while len(self.stub.inputs) < 2 and time.time() < deadline: time.sleep(0.05)
        self.assertEqual(self.stub.inputs[1], 'Merci')    # compte rendu déjà transmis : pas répété

    def test_notice_event_published_to_subscribers(self):
        self.feed.poll_once(); sid = self.be.active_id()
        q, _ = self.be.subscribe(sid)
        self.event('t_ffffffff', 'completed', {}); self.feed.poll_once()
        ev = q.get(timeout=2)
        self.assertEqual(ev['type'], 'feed'); self.assertEqual(ev['ref']['task'], 't_ffffffff')

    def test_old_database_is_migrated(self):
        old = Path(self.tmp.name) / 'old.db'
        c = sqlite3.connect(old)
        c.executescript("create table conversations(id text primary key, hermes_session text not null, title text, created real, active integer default 0);"
                        "create table messages(id integer primary key autoincrement, conv text not null, role text not null, text text not null, ts real not null, submission text);"
                        "insert into conversations values('c1','mc-x','t',1,1); insert into messages(conv,role,text,ts) values('c1','user','salut',1);")
        c.commit(); c.close()
        be = backend_api.ApiBackend(old, self.stub, 'gpt5')
        self.assertEqual(be.messages('c1')['messages'][0]['text'], 'salut')



class OtherBoardCardTests(unittest.TestCase):
    def test_card_of_another_board_is_readable(self):
        import server
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); (d / 'kanban/boards/gona').mkdir(parents=True)
            default = d / 'kanban.db'; db(default, "create table tasks(id text primary key, title text);").close()
            g = db(d / 'kanban/boards/gona/kanban.db', "create table tasks(id text primary key, title text);")
            g.execute("insert into tasks values('t_12345678','Carte du board gona')"); g.commit(); g.close()
            with patch.object(server, 'KANBAN_DB', default):
                self.assertEqual(server.read_kanban('t_12345678')['task']['title'], 'Carte du board gona')
                with self.assertRaises(ValueError): server.read_kanban('t_87654321')



class ClosureNoticeTests(FeedTests):
    def setUp(self):
        FeedTests.setUp(self)

    def test_completed_at_4_of_6_is_not_announced_as_success(self):
        plan = {'steps': [{'label': 'a%d' % i, 'done': i <= 4} for i in range(1, 7)], 'next': ''}
        self.k.execute("insert into tasks(id,title,result,block_kind,status) values('t_p1','Audit','x',NULL,'done')")
        self.k.execute("insert into task_events(task_id,run_id,kind,payload,created_at) values('t_p1',1,'heartbeat',?,1)", (json.dumps({'note': 'MC_PLAN_V1 ' + json.dumps(plan)}),))
        row = {'id': 't_p1', 'title': 'Audit', 'result': 'x', 'status': 'done', 'body': ''}
        closed = feed.closure_of(self.k, row)
        self.assertEqual(closed['verdict'], 'partial')
        n = feed.kanban_notice('default', row, 'completed', '{}', 9, closed)
        self.assertNotIn('terminée', json.dumps(n, ensure_ascii=False))
        self.assertIn('4/6', json.dumps(n, ensure_ascii=False))
        ok = feed.kanban_notice('default', row, 'completed', '{}', 9, None)
        self.assertIn('terminée', json.dumps(ok, ensure_ascii=False))



class WaitOnlyWithRealDecisionTests(unittest.TestCase):
    def test_needs_input_without_a_toi_decision_is_neutral_blocked(self):
        import qcm
        with tempfile.TemporaryDirectory() as d:
            old = qcm.QCM_DIR; qcm.QCM_DIR = Path(d)
            try:
                row = {'id': 't_6d937a03', 'title': '/goal', 'result': 'fini', 'status': 'blocked',
                       'body': '', 'block_kind': 'needs_input'}
                n = feed.kanban_notice('gona', row, 'blocked',
                                       {'kind': 'needs_input', 'reason': 'Travail fini, garde de plan sans preuves.'}, 12)
                self.assertEqual(n['state'], 'blocked'); self.assertEqual(n['ref']['state'], 'blocked')
                self.assertNotIn('atoi', n['ref'])
                self.assertNotIn('attend', n['text'].lower()); self.assertIn('Travail fini', n['text'])
                # Board Pilotage : la carte en attente EST listée dans « À décider » de l'onglet « À toi ».
                n2 = feed.kanban_notice('default', row, 'blocked', {'kind': 'needs_input', 'reason': 'Travail fini.'}, 13)
                self.assertEqual((n2['state'], n2['ref'].get('atoi')), ('waiting', True))
                self.assertNotIn('attend', n2['text'].lower())
            finally:
                qcm.QCM_DIR = old


if __name__ == '__main__':
    unittest.main()
