import json, os, sqlite3, sys, tempfile, time, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import atoi, backend_api, qcm, tasks
from unittest.mock import patch

K = """create table tasks(id text primary key, title text, body text, assignee text, status text, priority integer,
  created_by text, created_at integer, started_at integer, completed_at integer, tenant text, result text, block_kind text,
  idempotency_key text, session_id text, current_run_id integer, worker_pid integer, last_heartbeat_at integer);
create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);
create table task_comments(id integer primary key, task_id text, author text, body text, created_at integer);
create table task_links(id integer primary key autoincrement, parent_id text, child_id text);
create table task_runs(id integer primary key, task_id text, claim_lock text, worker_pid integer);"""


class Stub:
    def __init__(self): self.inputs = []; self.instr = []; self.n = 0
    def start_run(self, text, session, key, instructions=None, **kw): self.inputs.append(text); self.instr.append(instructions); self.n += 1; return 'run_%d' % self.n
    def steer(self, rid, text): return {'accepted': False}
    def events(self, rid): return iter(())
    def status(self, rid): return {'status': 'completed', 'output': 'ok'}


class TasksTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = Path(self.tmp.name)
        self.kb = t / 'gona.db'; self.st = t / 'state.db'; self.chat = t / 'chat.db'
        c = sqlite3.connect(self.kb); c.executescript(K); c.commit(); c.close()
        s = sqlite3.connect(self.st); s.executescript('create table sessions(id text primary key, parent_session_id text, estimated_cost_usd real, actual_cost_usd real)'); s.commit(); s.close()
        os.environ['FAKE_KDB'] = str(self.kb)
        self._env_old = {k: os.environ.get(k) for k in ('GONA_HUMAN_STOP_SCRIPT', 'GONA_HUMAN_STOP_PYTHON', 'FAKE_STOP_FAIL')}
        os.environ['GONA_HUMAN_STOP_SCRIPT'] = str(ROOT / 'tests/e2e/fake_human_stop.py')
        os.environ['GONA_HUMAN_STOP_PYTHON'] = sys.executable
        os.environ.pop('FAKE_STOP_FAIL', None)
        self.qd = t / 'qcm'; (self.qd / 'sets').mkdir(parents=True)
        self._pq = patch.object(qcm, 'QCM_DIR', self.qd); self._pq.start()
        self.stub = Stub(); self.boot()

    def boot(self):
        self.be = backend_api.ApiBackend(self.chat, self.stub, 'gpt5')
        self.tb = tasks.TaskBoard(self.be, lambda b: self.kb if b == 'gona' else None, self.st, str(ROOT / 'tests/e2e/fake_hermes.py'))
        self.be.tasks = self.tb; self.be.script = '/x/mc_task.py'

    def tearDown(self):
        time.sleep(0.4)
        for k, v in self._env_old.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
        self._pq.stop(); self.tmp.cleanup()

    def sql(self, q, *a):
        c = sqlite3.connect(self.kb); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r

    def start(self, title='Étude', sub='imac-mc-s1'):
        sid = self.be.active_id()
        self.be.send(sid, 'lance ' + title, sub)
        return self.be.start_task(title, 'Rapport écrit', 'Brief détaillé')['task']

    def test_start_creates_linked_card_with_tenant_and_body(self):
        t = self.start()
        row = self.sql('select title,assignee,tenant,created_by,body,status from tasks where id=?', t)[0]
        self.assertEqual(row[:4], ('Étude', 'gpt5', 'arpagona', 'gona-chat'))
        self.assertIn('Condition de fin', row[4]); self.assertIn('imac-mc-s1', row[4])
        snap = self.tb.snapshot()
        self.assertEqual(snap['tasks'][0]['origin'], 'imac-mc-s1'); self.assertEqual(snap['running'], 0); self.assertEqual(snap['queued'], 1)

    def test_done_pill_falls_back_to_completed_event_summary(self):
        a = self.start('A', 's-a2')
        self.sql("update tasks set status='done', result=NULL where id=?", a)
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", a, 'completed',
                 json.dumps({'result_len': 0, 'summary': '/tmp/t2_c.txt contient « rouge ». PR #101 fusionnée.'}), 2)
        item = self.tb.snapshot()['tasks'][0]
        self.assertEqual(item['state'], 'done')
        self.assertEqual(item['result'], '/tmp/t2_c.txt contient « rouge ». PR #101 fusionnée.')

    def test_done_pill_prefers_result_then_worker_result_then_comment(self):
        a = self.start('A', 's-a3')
        self.sql("update tasks set status='done', result='Résultat direct' where id=?", a)
        self.assertEqual(self.tb.snapshot()['tasks'][0]['result'], 'Résultat direct')
        self.sql("update tasks set result='' where id=?", a)
        self.sql("insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)", a, 'gpt5', 'Dernier commentaire', 3)
        self.assertEqual(self.tb.snapshot()['tasks'][0]['result'], 'Dernier commentaire')
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", a, 'worker_result',
                 json.dumps({'summary': 'Résumé worker'}), 4)
        self.assertEqual(self.tb.snapshot()['tasks'][0]['result'], 'Résumé worker')

    def test_pill_states_follow_the_card_and_survive_restart(self):
        a, b = self.start('A', 's-a1'), self.start('B', 's-b1')
        self.sql("update tasks set status='running', current_run_id=17, worker_pid=123, last_heartbeat_at=? where id=?", int(time.time()), a)
        self.sql("update tasks set status='blocked', block_kind='needs_input' where id=?", b)
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", b, 'blocked', json.dumps({'reason': 'Quelle option ?'}), 1)
        atoi.demander(b, 'Valider l’option A pour B ?', contexte='Oui = option A ; non = option B.', recommandation='oui')
        self.boot()   # redémarrage : tout est relu dans le Kanban
        snap = self.tb.snapshot(); st = {t['task']: t for t in snap['tasks']}
        self.assertEqual((st[a]['state'], st[b]['state']), ('running', 'waiting'))
        self.assertEqual(st[b]['question'], '')   # règle À toi : la question vit dans « À toi » seulement
        self.assertEqual(st[b]['label'], 'attend ton geste'); self.assertEqual(st[b]['who'], 'toi')
        self.assertEqual(st[b]['detail'], 'ta réponse dans l’onglet À toi')
        self.assertEqual(st[a]['label'], 'en cours'); self.assertEqual(st[a]['detail'], 'démarrage')
        self.assertEqual(st[b]['atoi']['etat'], 'atoi')
        self.assertEqual((snap['running'], snap['waiting']), (1, 1))
        self.sql("update tasks set status='done', result='Fini' where id=?", a)
        self.assertEqual({t['task']: t['state'] for t in self.tb.snapshot()['tasks']}[a], 'done')
        self.sql("update tasks set status='blocked' where id=?", a); self.sql("update tasks set status='done' where id=?", a)

    def test_blocage_technique_ou_capacite_n_est_jamais_t_attend(self):
        # Carte bloquée côté GONA (budget de tour, capacité, garde de preuve) : état distinct « bloquée côté GONA »,
        # qui agit = GONA, raison en une phrase de français simple, aucune attente comptée pour Thibaud.
        # Règle À toi : « attend ton geste » = uniquement une vraie décision ouverte dans « À toi ».
        t = self.start('Budget', 's-bud')
        self.sql("update tasks set status='blocked', block_kind='transient' where id=?", t)
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", t, 'blocked',
                 json.dumps({'kind': 'transient', 'reason': 'Budget de tour épuisé : reste la fusion et la clôture.'}), 1)
        item = self.tb.get(t)
        self.assertEqual((item['state'], item['label'], item['who'], item['question']), ('blocked', 'bloquée côté GONA', 'GONA', ''))
        self.assertEqual(item['detail'], 'budget de tours épuisé, GONA reprendra la suite')
        self.assertNotIn('attend', item['label'] + item['detail'])
        self.assertEqual(item['atoi']['texte'], '')
        snap = self.tb.snapshot()
        self.assertEqual((snap['waiting'], snap['blocked'], snap['paused']), (0, 1, 1))
        # Blocage capability : même état, jamais « attend ton geste ».
        self.sql("update tasks set status='blocked', block_kind='capability' where id=?", t)
        self.assertEqual((self.tb.get(t)['state'], self.tb.get(t)['question']), ('blocked', ''))
        self.assertEqual(self.tb.snapshot()['waiting'], 0)
        # Un needs_input SANS décision ouverte dans « À toi » n'est jamais « attend ton geste » : bloquée côté GONA + raison claire.
        self.sql("update tasks set status='blocked', block_kind='needs_input' where id=?", t)
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", t, 'blocked',
                 json.dumps({'kind': 'needs_input', 'reason': 'Travail fini (PR 271 fusionnée commit 4c647e6), garde de plan sans preuve à l’étape 1.'}), 2)
        item = self.tb.get(t)
        self.assertEqual((item['state'], item['label'], item['question']), ('blocked', 'bloquée côté GONA', ''))
        self.assertNotIn('attend', item['label'] + item['detail'])
        self.assertEqual(item['detail'], 'clôture refusée : une preuve manque, GONA la refait')   # une phrase, sans jargon
        self.assertNotIn('PR', item['detail']); self.assertNotIn('4c647e6', item['detail'])
        self.assertEqual(self.tb.snapshot()['waiting'], 0); self.assertEqual(self.tb.snapshot()['blocked'], 1)
        # Avec une décision RÉELLEMENT ouverte dans « À toi » (lot QCM), c'est une vraie attente de réponse.
        atoi.demander(t, 'Valider le budget de tour restant ?', contexte='Oui = continue ; non = arrête.', recommandation='oui')
        item = self.tb.get(t)
        self.assertEqual(item['state'], 'waiting'); self.assertEqual(item['label'], 'attend ton geste')
        self.assertEqual(self.tb.snapshot()['waiting'], 1)
        self.assertEqual(item['question'], '')   # la question reste dans « À toi », jamais ici

    def test_never_counts_queue_triage_or_lost_signal_as_running(self):
        task = self.start()
        for status, expected in [('ready', 'queued'), ('todo', 'queued'), ('triage', 'blocked'),
                                 ('review', 'blocked'), ('running', 'unconfirmed')]:
            with self.subTest(status=status):
                self.sql('update tasks set status=? where id=?', status, task)
                snap = self.tb.snapshot()
                self.assertEqual(snap['running'], 0)
                self.assertEqual(snap['tasks'][0]['state'], expected)
                self.assertIsNone(self.tb.get(task)['decision'])
        self.sql("update tasks set current_run_id=17, worker_pid=123, last_heartbeat_at=? where id=?", int(time.time()) - 900, task)
        item = self.tb.get(task)
        self.assertEqual(item['state'], 'unconfirmed')
        self.assertTrue(item['detail'].startswith('sans nouvelles depuis'), item['detail'])
        self.assertIn('dernier signe à', item['detail'])
        # un long appel d'outil (banc, build) ne fait pas un « signal perdu » : 5 min de silence reste « en cours »
        self.sql("update tasks set last_heartbeat_at=? where id=?", int(time.time()) - 300, task)
        self.assertEqual(self.tb.get(task)['state'], 'running')
        self.sql("update tasks set last_heartbeat_at=? where id=?", int(time.time()), task)
        self.assertEqual(self.tb.get(task)['state'], 'running')
        self.sql("update tasks set status='ready' where id=?", task)
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", task, 'respawn_guarded', '{}', 13)
        self.assertEqual(self.tb.get(task)['state'], 'blocked')

    def test_presence_separates_work_wait_stale_queue_and_rest_without_duplicates(self):
        now = int(time.time())
        self.assertEqual(self.tb.snapshot()['presence']['mode'], 'rest')
        a, b, c, d, e = [self.start(n, 's-p%d' % i) for i, n in enumerate('ABCDE')]
        p = self.tb.snapshot()['presence']
        self.assertEqual((p['mode'], p['count'], p['queued'], p['working']), ('queued', 5, 5, 0))   # une file n'est pas du travail
        self.sql("update tasks set status='running', current_run_id=1, worker_pid=9, last_heartbeat_at=? where id=?", now - 900, c)
        p = self.tb.snapshot()['presence']
        self.assertEqual((p['mode'], p['stale'], p['working']), ('stale', 1, 0))   # signal périmé ≠ travail
        self.sql("update tasks set status='blocked', block_kind='needs_input' where id=?", d)
        atoi.demander(d, 'Valider la carte D ?', contexte='Oui = on continue ; non = on arrête.', recommandation='oui')
        p = self.tb.snapshot()['presence']
        self.assertEqual((p['mode'], p['count'], p['waiting']), ('waiting', 1, 1))
        self.sql("update tasks set last_heartbeat_at=? where id=?", now, c)
        # Cartes nées d'une décision (jamais liées au chat) : la liste du board les voit, sans doublon avec les cartes liées.
        self.sql("insert into tasks(id,title,status,assignee,tenant,current_run_id,worker_pid,last_heartbeat_at) values('t_aaaaaaaa','Cron GONA','running','gpt5','arpagona',5,7,?)", now)
        self.sql("insert into tasks(id,title,status,assignee,tenant,current_run_id,worker_pid,last_heartbeat_at) values('t_bbbbbbbb','Signal perdu','running','gpt5','arpagona',5,7,?)", now - 900)
        self.sql("insert into tasks(id,title,status,assignee,tenant) values('t_cccccccc','Sans run','running','gpt5','arpagona')")
        self.sql("insert into tasks(id,title,status,assignee,tenant,current_run_id,worker_pid,last_heartbeat_at) values('t_dddddddd','Autre tenant','running','gpt5','lab3d',5,7,?)", now)
        snap = self.tb.snapshot(); p = snap['presence']
        self.assertEqual((p['mode'], p['count'], p['working'], p['waiting'], p['queued'], p['stale']), ('working', 2, 2, 1, 3, 2))
        self.assertEqual(sorted(p['tasks']['working']), sorted([c, 't_aaaaaaaa']))
        shown = {x['task']: x['state'] for x in snap['tasks']}
        self.assertEqual((shown['t_aaaaaaaa'], shown['t_bbbbbbbb'], shown['t_cccccccc']), ('running', 'unconfirmed', 'unconfirmed'))
        self.assertNotIn('t_dddddddd', shown)   # autre tenant : hors de cette liste
        self.assertEqual(snap['extra'], [])      # plus de liste séparée : tout est dans tasks
        self.assertEqual(snap['tasks'][0]['task'], d)   # ce qui attend Thibaud vient en tête
        self.assertEqual(len(set(sum(p['tasks'].values(), []))), sum(len(v) for v in p['tasks'].values()))   # aucun doublon entre groupes
        self.sql("update tasks set status='archived' where id in (?,?,?,?,?)", a, b, c, d, e)
        self.sql("update tasks set status='archived' where id in ('t_bbbbbbbb','t_cccccccc')")
        self.sql("update tasks set status='done', result='fini' where id='t_aaaaaaaa'")
        p = self.tb.snapshot()['presence']
        self.assertEqual((p['mode'], p['count'], p['working'] + p['waiting'] + p['blocked'] + p['queued'] + p['stale']), ('rest', 0, 0))   # archivée = plus rien sous le chat

    def test_explicit_plan_and_decision_only_in_a_toi_card(self):
        task = self.start(); plan = {'steps': [{'label': 'Écrire', 'done': False}], 'next': 'Écrire'}
        for note, ts in ((tasks.PLAN_MARK + json.dumps(plan), 10), (tasks.PLAN_MARK + '{faux}', 11), ('activité', 12)):
            self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)",
                     task, 'heartbeat', json.dumps({'note': note}), ts)
        self.boot()
        self.assertEqual(self.tb.get(task)['progress'], dict(plan, updated_at=10))
        self.assertFalse(any(tasks.PLAN_MARK in s['text'] for s in self.tb.get(task)['steps']))
        # la décision existe dans À toi AVANT le blocage
        lot = atoi.demander(task, 'Écrire le brouillon ?', contexte='Oui = je l’écris.', recommandation='oui')['lot']
        self.sql("update tasks set status='blocked', block_kind='needs_input' where id=?", task)
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", task, 'blocked',
                 json.dumps({'kind': 'needs_input', 'reason': 'En attente de ta réponse dans À toi (lot %s)' % lot}), 13)
        fiche = self.tb.get(task)
        self.assertIsNone(fiche['decision'])                     # aucune question ni formulaire dans la fiche
        self.assertEqual(fiche['question'], '')
        self.assertEqual((fiche['atoi']['etat'], fiche['atoi']['lien']), ('atoi', {'view': 'pdca', 'item': 'qcm'}))
        self.assertNotIn('brouillon', json.dumps(fiche, ensure_ascii=False))
        # le chat ne peut ni répondre à la décision ni débloquer cette carte
        with self.assertRaises(tasks.TaskError):
            self.tb.reply(task, 'Oui', 'decision-1')
        with self.assertRaises(tasks.TaskError):
            self.tb.reply(task, 'Oui')
        self.assertEqual(self.tb.get(task)['state'], 'waiting')

    def test_park_and_archive_outside_active_list(self):
        a, b = self.start(), self.start('Autre', 'imac-mc-s2')
        self.sql("update tasks set status='blocked'")
        self.assertEqual(self.tb.snapshot()['presence']['mode'], 'rest')
        with self.assertRaises(tasks.TaskError):
            self.tb.manage(a, 'schedule', until='2020-01-01T10:00:00Z')
        self.tb.manage(a, 'schedule', until=None)
        self.tb.manage(b, 'archive')
        snap = self.tb.snapshot()
        self.assertEqual(snap['tasks'], [])
        self.assertEqual([x['task'] for x in snap['deferred']], [a])
        self.tb.manage(a, 'continue', text='Reprendre le dossier')
        self.assertEqual(self.tb.get(a)['status'], 'ready')
        with self.assertRaises(tasks.TaskError):
            self.tb.manage(b, 'continue', text='Ne pas reprendre')

    def test_report_date_et_presence_sans_fausse_alerte(self):
        t = self.start()
        self.sql("update tasks set status='blocked' where id=?", t)
        self.tb.manage(t, 'schedule', until='2090-01-05T09:00:00+01:00')
        payload = self.sql("select payload from task_events where task_id=? and kind='scheduled'", t)[0][0]
        self.assertEqual(json.loads(payload)['args'][1:3], ['--until', '2090-01-05T09:00:00+01:00'])
        self.assertEqual(self.tb.snapshot()['presence']['blocked'], 0)
        self.assertEqual(self.tb.get(t)['state'], 'scheduled')

    def test_instruction_sans_vote_sur_carte_non_liee(self):
        t = 't_abcdef12'
        self.sql("insert into tasks(id,title,status,assignee,tenant,block_kind) values(?, 'Banc','blocked','gpt5','arpagona','needs_input')", t)
        atoi.demander(t, 'Valider le test ?', contexte='Oui = on continue ; non = on arrête.', recommandation='oui')
        self.assertEqual(self.tb.get(t)['state'], 'waiting')
        with patch.object(atoi, 'verrou_securite', return_value='sécurité'):
            for op in ('continue', 'schedule'):
                with self.assertRaises(tasks.TaskError):
                    self.tb.manage(t, op, text='Essai', lot=atoi.etat_carte(t)['lot'])
        self.tb.manage(t, 'continue', text='Explorer une autre piste', lot=atoi.etat_carte(t)['lot'])
        self.assertEqual(self.tb.get(t)['status'], 'ready')
        self.assertEqual(atoi.etat_carte(t)['etat'], 'ferme')
        self.assertEqual(self.sql('select body from task_comments where task_id=?', t), [('Explorer une autre piste',)])

    def test_stop_interdit_report_et_consigne(self):
        t = self.start()
        self.tb.stop(t)
        for op in ('continue', 'schedule'):
            with self.assertRaises(tasks.TaskError):
                self.tb.manage(t, op, text='Essai')
        self.tb.manage(t, 'archive')
        self.assertEqual(self.tb.get(t)['status'], 'archived')

    def test_failed_when_gave_up(self):
        a = self.start()
        self.sql("update tasks set status='blocked' where id=?", a)
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", a, 'gave_up', '{}', 1)
        self.assertEqual(self.tb.snapshot()['tasks'][0]['state'], 'failed')

    def test_old_instruction_cannot_restart_a_human_stop(self):
        task = self.start()
        self.sql("update tasks set status='blocked' where id=?", task)
        self.sql('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)',
                 task, 'blocked', json.dumps({'reason': 'Arrêtée par Thibaud'}), 1)
        with self.assertRaises(tasks.TaskError):
            self.tb.reply(task, 'Consigne préparée avant l’arrêt')
        self.assertEqual(self.sql('select status from tasks where id=?', task)[0][0], 'blocked')
        self.assertFalse(self.sql('select body from task_comments where task_id=?', task))

    def test_reply_unblocks_only_the_targeted_card(self):
        a, b = self.start('A', 's-a1'), self.start('B', 's-b1')
        for x in (a, b): self.sql("update tasks set status='blocked', block_kind='needs_input' where id=?", x)
        sid = self.be.active_id(); time.sleep(0.5); n0 = self.stub.n
        r = self.be.reply_to_task(sid, 'Option 2', 'imac-mc-r1', b)
        self.assertEqual(r['state'], 'routed'); self.assertTrue(r['resumed'])
        self.assertEqual(self.sql('select status from tasks where id=?', a)[0][0], 'blocked')
        self.assertEqual(self.sql('select status from tasks where id=?', b)[0][0], 'ready')
        self.assertEqual(self.sql('select author,body from task_comments where task_id=?', b), [('thibaud', 'Option 2')])
        self.assertEqual(self.sql('select count(*) from task_comments where task_id=?', a)[0][0], 0)
        self.assertEqual(self.stub.n, n0)   # aucun tour du chat n'est lancé
        msgs = self.be.messages(sid)['messages']
        self.assertEqual(msgs[-1]['ref'], {'type': 'reply', 'task': b})
        self.assertEqual(self.be.reply_to_task(sid, 'Option 2', 'imac-mc-r1', b)['state'], 'duplicate')

    def test_reply_to_foreign_or_bad_card_refused(self):
        self.sql("insert into tasks(id,title,status) values('t_deadbeef','Autre','blocked')")
        with self.assertRaises(tasks.TaskError): self.tb.reply('t_deadbeef', 'x')
        with self.assertRaises(tasks.TaskError): self.tb.reply('../../etc', 'x')
        with self.assertRaises(tasks.TaskError): self.tb.reply(self.start(), '   ')

    def test_reply_allowed_on_card_cited_by_a_feed_notice(self):
        self.sql("insert into tasks(id,title,status,block_kind) values('t_feed0001','Carte du fil','blocked','needs_input')")
        with self.be._db() as c:
            c.execute("insert into messages(conv,role,text,ts,source,kind,ref,seen) values(?,?,?,?,?,?,?,1)", (self.be.active_id(), 'notice', 'x', time.time(), 'kanban:gona:1', 'kanban',
                      json.dumps({'type': 'kanban', 'task': 't_feed0001', 'board': 'gona'})))
        self.assertTrue(self.tb.reply('t_feed0001', 'Oui')['resumed'])

    def test_stop_blocks_and_marks_stopped(self):
        a = self.start(); self.sql("update tasks set status='running' where id=?", a)
        res = self.tb.stop(a)
        self.assertEqual(res['state'], 'stopped'); self.assertTrue(res['verified_dead'])
        self.assertEqual(res['worker_pids_killed'], [4242]); self.assertEqual(res['status'], 'blocked')
        self.assertEqual(self.sql('select status, block_kind from tasks where id=?', a)[0], ('blocked', 'capability'))
        self.assertEqual(self.tb.snapshot()['tasks'][0]['state'], 'stopped')
        self.boot(); self.assertEqual(self.tb.snapshot()['tasks'][0]['state'], 'stopped')   # tient après redémarrage

    def test_stop_refused_keeps_task_open_and_reports_error(self):
        a = self.start(); self.sql("update tasks set status='running' where id=?", a)
        os.environ['FAKE_STOP_FAIL'] = '1'
        with self.assertRaises(tasks.TaskError): self.tb.stop(a)
        self.assertEqual(self.sql('select status from tasks where id=?', a)[0][0], 'running')
        c = sqlite3.connect(self.chat)
        self.assertEqual(c.execute('select stopped from bg_tasks where task=?', (a,)).fetchone()[0], 0)
        c.close()
        self.assertNotEqual(self.tb.snapshot()['tasks'][0]['state'], 'stopped')

    def test_open_cap_and_validation(self):
        for i in range(tasks.OPEN_CAP): self.start('T%d' % i, 's-%d' % i)
        with self.assertRaises(tasks.TaskError): self.start('Trop', 's-x')
        with self.assertRaises(tasks.TaskError): self.tb.start('', 'c', 'b', 'c', 'o')

    def test_start_is_idempotent_per_origin_and_title(self):
        sid = self.be.active_id(); self.be.send(sid, 'm', 'imac-mc-same')
        a = self.be.start_task('Même', 'c', 'b')['task']; b = self.be.start_task('Même', 'c', 'b')['task']
        self.assertEqual(a, b); self.assertEqual(len(self.tb.snapshot()['tasks']), 1)

    def test_cost_checkpoint_once_per_step_with_partial_results(self):
        a = self.start(); self.sql("update tasks set status='running' where id=?", a)
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", a, 'owner_admitted', json.dumps({'session_id': 'S1'}), 1)
        self.sql("insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)", a, 'gpt5', 'Premier jet : 3 pistes retenues', 1)
        s = sqlite3.connect(self.st); s.execute("insert into sessions values('S1',null,3.0,null)"); s.commit()
        self.assertEqual(self.tb.tick(), 0)   # 3 $ < 5 $
        s.execute("update sessions set estimated_cost_usd=5.4 where id='S1'"); s.commit()
        s.execute("insert into sessions values('S1b','S1',1.0,null)"); s.commit()   # sous-session comptée
        self.assertEqual(self.tb.tick(), 1); self.assertEqual(self.tb.tick(), 0); self.boot(); self.assertEqual(self.tb.tick(), 0)
        n = [m for m in self.be.messages(self.be.active_id())['messages'] if m['role'] == 'notice'][-1]
        self.assertEqual(n['ref']['type'], 'checkpoint'); self.assertIn('6.40 $', n['text']); self.assertIn('Premier jet', n['text'])
        s.execute("update sessions set estimated_cost_usd=11 where id='S1'"); s.commit()
        self.assertEqual(self.tb.tick(), 1)   # palier suivant (10 $)

    def test_threshold_setting(self):
        self.assertEqual(self.tb.threshold(), 5.0)
        self.assertEqual(self.tb.set_threshold('2,5'), 2.5); self.boot(); self.assertEqual(self.tb.threshold(), 2.5)
        for bad in ('0', 'abc', '9999'):
            with self.assertRaises(tasks.TaskError): self.tb.set_threshold(bad)
        self.assertIn('2.50', self.be.command(self.be.active_id(), '/seuil')['text'])

    def test_agent_gets_instructions_and_open_tasks_without_question(self):
        a = self.start()
        self.sql("update tasks set status='blocked', block_kind='needs_input' where id=?", a)
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", a, 'blocked', json.dumps({'reason': 'Budget ?'}), 1)
        atoi.demander(a, 'Valider la suite de la carte A ?', contexte='Oui = continue ; non = arrête.', recommandation='oui')
        sid = self.be.active_id(); self.be.send(sid, 'Option B', 'imac-mc-s2'); time.sleep(1.2)
        ctx = self.stub.inputs[-1]
        self.assertIn('Tâches de fond ouvertes', ctx); self.assertIn(a, ctx)
        self.assertIn('attend ton geste', ctx); self.assertIn('ta réponse dans l’onglet À toi', ctx)
        self.assertNotIn('Budget ?', ctx)   # jamais la question dans le chat
        self.assertIn('/x/mc_task.py start', self.stub.instr[-1]); self.assertIn('reply <t_id>', self.stub.instr[-1])
        self.assertIn("ne lit ses questions QUE dans l'onglet « À toi »", self.stub.instr[-1])
        self.assertIn("n'utilise pas reply pour répondre à une décision", self.stub.instr[-1])

    def test_origin_is_the_running_turn_message(self):
        sid = self.be.active_id(); self.be.send(sid, 'un', 'imac-mc-first'); self.be.send(sid, 'deux', 'imac-mc-second'); time.sleep(1.2)
        self.assertEqual(self.be.origin_of_turn(sid), 'imac-mc-second')


    # -- clôture : l'affichage dit la vérité même si une clôture a eu lieu par un chemin sans la garde ---------------
    def plan_event(self, tid, done, total, run=1):
        plan = {'steps': [{'label': 'étape %d' % i, 'done': i <= done} for i in range(1, total + 1)], 'next': ''}
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", tid, run, 'heartbeat',
                 json.dumps({'note': 'MC_PLAN_V1 ' + json.dumps(plan)}), int(time.time()))

    def test_done_at_4_of_6_is_never_shown_as_done(self):
        a = self.start('A', 's-clo1')
        self.plan_event(a, 4, 6)
        self.sql("update tasks set status='done', result='Contrôle visuel NON FAIT' where id=?", a)
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 1, 'completed', '{}', int(time.time()))
        snap = self.tb.snapshot(); item = snap['tasks'][0]
        self.assertEqual(item['state'], 'partial')
        self.assertEqual(item['label'], 'clôture incomplète'); self.assertEqual(item['who'], '')
        self.assertIn('2 étapes restantes', item['detail'])
        self.assertEqual(item['closure']['remaining'], ['étape 5', 'étape 6'])
        self.assertIn('4/6', item['closure']['text']); self.assertEqual(snap['partial'], 1)

    def test_done_6_of_6_by_final_run_stays_done_and_planless_card_unchanged(self):
        a = self.start('A', 's-clo2'); self.plan_event(a, 6, 6, run=2)
        self.sql("update tasks set status='done', result='ok' where id=?", a)
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 2, 'completed', '{}', int(time.time()))
        self.assertEqual(self.tb.snapshot()['tasks'][0]['state'], 'done')
        self.assertIsNone(self.tb.snapshot()['tasks'][0]['closure'])
        self.sql("update tasks set body='Carte ancienne', status='done' where id=?", a)
        self.sql("delete from task_events where kind='heartbeat'")
        self.assertEqual(self.tb.snapshot()['tasks'][0]['state'], 'done')

    def test_done_6_of_6_published_by_a_previous_run_is_partial(self):
        a = self.start('A', 's-clo3'); self.plan_event(a, 6, 6, run=1)
        self.sql("update tasks set status='done', result='ok' where id=?", a)
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 2, 'completed', '{}', int(time.time()))
        item = self.tb.snapshot()['tasks'][0]
        self.assertEqual((item['state'], item['closure']['code']), ('partial', 'stale_plan'))

    def test_coordinator_closure_of_complete_plan_is_done_not_partial(self):
        # Rejeu du cas t_6d937a03 : plan 7/7 publié par le worker (run 546), carte close par le coordinateur
        # (run 552 sans worker). Ce n'est PAS « clôturée · plan incomplet ».
        a = self.start('A', 's-clo3b'); self.plan_event(a, 7, 7, run=546)
        self.sql("insert into task_runs(id,task_id,claim_lock,worker_pid) values(546,?, 'claim', 4242)", a)
        self.sql("insert into task_runs(id,task_id,claim_lock,worker_pid) values(552,?, NULL, NULL)", a)
        self.sql("update tasks set status='done', result='ok' where id=?", a)
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 552, 'completed', '{}', int(time.time()))
        snap = self.tb.snapshot(); item = snap['tasks'][0]
        self.assertEqual((item['state'], item['label'], item['who']), ('done', 'terminée', ''))
        self.assertIsNone(item['closure']); self.assertEqual(snap['partial'], 0)

    # -- clôture partielle : acquittement traçable (commentaire marqueur), jamais d'effacement ni de verdict réécrit ----
    def partial_card(self, key, at=1000):
        a = self.start('A', key); self.plan_event(a, 4, 6)
        self.sql("update tasks set status='done', result='reste 2 étapes' where id=?", a)
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 1, 'completed', '{}', at)
        return a

    def regularise(self, a, at, by='t_5c0569d1', reason='reste soldé par la reprise'):
        self.sql("insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)", a, 'gpt5',
                 'MC_CLOTURE_REGULARISEE ' + json.dumps({'by': by, 'reason': reason}), at)

    def test_unregularised_partial_is_always_counted_and_shown(self):
        a = self.partial_card('s-reg1')
        self.sql("insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)", a, 'gpt5', 'Régularisée (texte libre sans marqueur)', 2000)
        snap = self.tb.snapshot()
        self.assertEqual((snap['tasks'][0]['state'], snap['partial']), ('partial', 1))
        self.assertIsNone(snap['tasks'][0]['closure']['regularised'])

    def test_regularised_partial_is_not_counted_but_stays_readable(self):
        a = self.partial_card('s-reg2'); self.regularise(a, 2000)
        snap = self.tb.snapshot(); item = snap['tasks'][0]
        self.assertEqual((item['state'], snap['partial']), ('done', 0))
        self.assertEqual(item['closure']['verdict'], 'partial')           # verdict jamais réécrit
        self.assertEqual(item['closure']['remaining'], ['étape 5', 'étape 6'])
        self.assertEqual(item['closure']['regularised']['by'], 't_5c0569d1')
        self.assertIn('Clôture incomplète, régularisée par t_5c0569d1', item['closure']['text'])
        self.assertIn('4/6', item['closure']['text'])                      # historique conservé
        self.assertEqual(self.tb.get(a)['closure']['regularised']['comment'], 1)

    def test_regularisation_older_than_the_closure_does_not_apply(self):
        a = self.partial_card('s-reg3', at=3000); self.regularise(a, 2000)   # nouvelle clôture partielle après l'acquittement
        snap = self.tb.snapshot()
        self.assertEqual((snap['tasks'][0]['state'], snap['partial']), ('partial', 1))
        self.sql("insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)", a, 'gpt5', 'MC_CLOTURE_REGULARISEE {pas du json', 4000)
        self.assertEqual(self.tb.snapshot()['partial'], 1)                    # marqueur illisible ou sans « by » : ignoré

    # -- clarté de la liste (demande Thibaud 26/12/2026) ------------------------------------------------
    def test_card_born_from_a_decision_is_visible_and_done_24h_only(self):
        # 1. carte née d'un « oui » dans À toi : jamais liée au chat (aucune ligne bg_tasks) → visible quand même.
        now = int(time.time())
        self.sql("insert into tasks(id,title,status,assignee,tenant,created_at,current_run_id,worker_pid,last_heartbeat_at) "
                 "values('t_600d0001','GONA — Étude de marché',?,'gpt5','arpagona',?,3,8,?)", 'running', now - 60, now)
        # 2. terminée des dernières 24 h : visible ; terminée d'avant-hier : absente.
        self.sql("insert into tasks(id,title,status,assignee,tenant,created_at,completed_at,result) "
                 "values('t_600d0002','GONA — Travail du jour','done','gpt5','arpagona',?,?,?)", now - 3600, now - 120, '## En clair\nFini aujourd’hui.')
        self.sql("insert into tasks(id,title,status,assignee,tenant,created_at,completed_at,result) "
                 "values('t_600d0003','GONA — Travail d’hier','done','gpt5','arpagona',?,?,?)", now - 200000, now - 150000, 'vieux')
        snap = self.tb.snapshot(); st = {t['task']: t for t in snap['tasks']}
        self.assertIn('t_600d0001', st); self.assertEqual((st['t_600d0001']['state'], st['t_600d0001']['label']), ('running', 'en cours'))
        self.assertEqual(st['t_600d0001']['title'], 'Étude de marché')          # titre lisible, sans préfixe machine
        self.assertIn('t_600d0002', st); self.assertEqual((st['t_600d0002']['state'], st['t_600d0002']['label']), ('done', 'terminée'))
        self.assertEqual(st['t_600d0002']['result'], 'Fini aujourd’hui.')        # bloc « En clair » du résultat
        self.assertNotIn('t_600d0003', st)                                      # plus de 24 h : hors liste
        self.assertEqual(snap['done_recent'], 1)
        self.assertEqual(self.tb.get('t_600d0001')['state'], 'running')          # fiche accessible sans lien chat
        self.assertEqual(snap['presence']['working'], 1)

    def test_queued_says_behind_which_card_and_triage_decision_waits_for_me(self):
        parent = self.start('Parent', 's-par')
        child = self.start('Enfant', 's-enf')
        self.sql("insert into task_links(parent_id,child_id) values(?,?)", parent, child)
        self.sql("update tasks set status='blocked', block_kind='capability' where id=?", parent)
        item = self.tb.get(child)
        self.assertEqual((item['state'], item['label'], item['who']), ('queued', 'attend son tour', 'GONA'))
        self.assertEqual(item['detail'], 'derrière « Parent »')
        self.assertEqual(item['parents'], [parent])
        # triage + décision RÉELLEMENT ouverte dans À toi : c'est Thibaud qui doit agir, pas GONA.
        tri = self.start('Triage', 's-tri')
        self.sql("update tasks set status='triage', block_kind='needs_input' where id=?", tri)
        self.assertEqual(self.tb.get(tri)['state'], 'blocked')
        atoi.demander(tri, 'Peux-tu faire le geste ?', contexte='Oui = fait ; non = abandonne.', recommandation='oui')
        item = self.tb.get(tri)
        self.assertEqual((item['state'], item['label'], item['who']), ('waiting', 'attend ton geste', 'toi'))
        self.assertEqual(item['question'], '')   # la question reste dans À toi
        snap = self.tb.snapshot()
        self.assertEqual(snap['tasks'][0]['task'], tri)   # ce qui attend Thibaud est en tête de liste

    def test_running_shows_step_and_plain_reason_never_jargon(self):
        a = self.start('Étude', 's-etp')
        self.plan_event(a, 2, 5)
        self.sql("update tasks set status='running', current_run_id=4, worker_pid=11, last_heartbeat_at=? where id=?", int(time.time()), a)
        item = self.tb.get(a)
        self.assertEqual((item['state'], item['detail']), ('running', 'étape 3 sur 5'))
        # raison d'un blocage : une phrase, sans empreinte, sans chemin, sans nom d'outil.
        self.sql("update tasks set status='blocked', block_kind='capability' where id=?", a)
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", a, 'blocked', json.dumps(
            {'reason': 'Nouvelle session graphique GNOME arrêtée. Session graphique GNOME terminée vers 12:08 (GDM, '
                       'trousseau verrouillé, CDP 9225 fermé) : /home/thibaud/x et commit a1b2c3d4e5.'}), 3)
        item = self.tb.get(a)
        self.assertEqual(item['state'], 'blocked')
        self.assertEqual(item['detail'], 'session de l’ordinateur fermée, GONA attend qu’elle revienne')
        self.assertNotIn('/', item['detail']); self.assertNotIn('a1b2c3d4e5', item['detail'])

    def test_arret_par_thibaud_et_raison_en_code_ne_sont_jamais_bloques_cote_gona(self):
        a = self.start('Arrêtée', 's-arr')
        self.sql("update tasks set status='blocked', block_kind='capability' where id=?", a)
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", a, 'blocked',
                 json.dumps({'reason': 'Arrêtée par Thibaud depuis le chat'}), 5)
        item = self.tb.get(a)
        self.assertEqual((item['state'], item['label'], item['detail'], item['who']), ('stopped', 'arrêtée', 'arrêtée par Thibaud', ''))
        b = self.start('Code', 's-cod')
        self.sql("update tasks set status='blocked', block_kind='capability' where id=?", b)
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", b, 'blocked',
                 json.dumps({'reason': 'Initial_status'}), 6)
        item = self.tb.get(b)
        self.assertEqual(item['detail'], 'GONA doit reprendre')   # jamais un code brut à l'écran

    def test_titles_and_reasons_helpers(self):
        self.assertEqual(tasks.readable_title('À toi — Débloquer les 5 candidatures (version a1b2c3d4)'), 'Débloquer les 5 candidatures')
        self.assertEqual(tasks.readable_title('GONA — ' + 'mot ' * 40).endswith('…'), True)
        self.assertLessEqual(len(tasks.readable_title('GONA — ' + 'mot ' * 40)), 90)
        self.assertEqual(tasks.plain_sentence('PR 271 fusionnée commit 4c647e6 : /home/thibaud/x est servie. Autre phrase.'), 'La mise en ligne fusionnée la version en ligne : le fichier est servie')
        self.assertEqual(tasks.plain_sentence('PR, CI verte, fusion'), 'Mise en ligne, intégration verte, fusion')
        self.assertEqual(tasks.plain_sentence('Fusion des cartes ci-jointes'), 'Fusion des cartes ci-jointes')
        self.assertEqual(tasks.plain_result('## En clair\nDeux phrases. Point.\n\n## Détails\nt_12345678'), 'Deux phrases. Point.')

    def test_refused_closure_keeps_card_open_and_names_the_remainder(self):
        a = self.start('A', 's-clo4'); self.plan_event(a, 4, 6)
        self.sql("update tasks set status='running', current_run_id=1, worker_pid=NULL, last_heartbeat_at=? where id=?", int(time.time()), a)
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 1, 'completion_blocked_plan',
                 json.dumps({'code': 'plan_incomplete', 'done': 4, 'total': 6, 'remaining': ['étape 5', 'étape 6'], 'problems': []}), int(time.time()))
        item = self.tb.snapshot()['tasks'][0]
        self.assertNotIn(item['state'], ('done', 'partial', 'failed'))
        self.assertEqual(item['closure']['verdict'], 'refused'); self.assertIn('étape 6', item['closure']['text'])
        self.plan_event(a, 6, 6)   # plan republié après le refus : l'alerte disparaît
        self.assertIsNone(self.tb.snapshot()['tasks'][0]['closure'])

    # -- jalons utiles dans le fil et fiche vivante (31/12/2026) ---------------------------------------------------
    def plan(self, tid, steps, next='', run=1, ts=None):
        plan = {'steps': [{'label': l, 'done': d} for l, d in steps], 'next': next}
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", tid, run, 'heartbeat',
                 json.dumps({'note': 'MC_PLAN_V1 ' + json.dumps(plan)}), ts or int(time.time()))

    def proof(self, tid, step, text, author='gpt5', ts=None):
        body = 'MC_PROOF_V1 ' + json.dumps({'step': step, 'refs': ['text:' + text]})
        self.sql("insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)", tid, author, body, ts or int(time.time()))

    def notices(self, sid):
        return [m for m in self.be.messages(sid)['messages'] if m['role'] == 'notice']

    def new_conv(self):
        with self.be._db() as c:
            return self.be._new_conv(c)

    def test_silence_prolonge_reste_en_cours_puis_sans_nouvelles_jamais_en_panne(self):
        now = int(time.time())
        a = self.start('Banc Mistral', 'imac-mc-mistral')
        reg = "update tasks set status='running', current_run_id=1, worker_pid=NULL, last_heartbeat_at=? where id=?"
        self.sql(reg, now - 200, a)   # run du répartiteur : pas de pid, 3 min 20 sans battement → toujours en cours
        item = self.tb.get(a)
        self.assertEqual((item['state'], item['label']), ('running', 'en cours'))
        self.assertTrue(item['life']['fresh']); self.assertEqual(item['life']['source'], 'battement')
        self.sql(reg, now - 900, a)   # plus de 10 min sans le moindre signe : « sans nouvelles », pas « panne »
        item = self.tb.get(a)
        self.assertEqual((item['state'], item['label']), ('unconfirmed', 'sans nouvelles'))
        self.assertIn('sans nouvelles depuis', item['detail']); self.assertIn('dernier signe à', item['detail'])
        self.assertNotIn('panne', item['detail'])
        self.assertEqual(self.tb.tick(now=now - 800), 0)      # le silence ne fabrique ni jalon ni message
        self.assertEqual(self.notices(self.be.active_id()), [])

    def test_signe_de_vie_vient_des_preuves_et_jamais_des_commentaires_de_thibaud(self):
        now = int(time.time())
        a = self.start('Banc', 'imac-mc-vie')
        self.sql("update tasks set status='running', current_run_id=1, worker_pid=NULL, last_heartbeat_at=? where id=?", now - 900, a)
        self.sql("insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)", a, 'thibaud', 'Où ça en est ?', now - 5)
        self.assertEqual(self.tb.get(a)['state'], 'unconfirmed')   # un commentaire de Thibaud n'est pas un signe du worker
        self.proof(a, 1, 'Intégrité prouvée : les quatre fichiers sont conformes.', ts=now - 30)
        item = self.tb.get(a)
        self.assertEqual(item['state'], 'running')
        self.assertEqual(item['life']['source'], 'preuve')
        self.assertIn('Intégrité prouvée', item['last_result']['text'])
        self.assertIn('Intégrité prouvée', self.tb.snapshot()['tasks'][0]['last_result']['text'])

    def test_fiche_dit_heure_du_dernier_resultat_action_en_cours_et_suite(self):
        now = int(time.time())
        a = self.start('Banc', 'imac-mc-fiche2')
        self.sql("update tasks set status='running', current_run_id=1, last_heartbeat_at=? where id=?", now - 300, a)
        self.plan(a, [('Inspecter la sauvegarde', True), ('Tester la 3D ARMv7', False), ('Vérifier les licences', False)],
                  next='Inspecter la sauvegarde', ts=now - 120)
        item = self.tb.get(a)
        self.assertEqual(item['current'], 'Inspecter la sauvegarde')
        self.assertEqual(item['next_step'], 'Tester la 3D ARMv7')
        self.assertIn('Inspecter la sauvegarde', item['last_result']['text'])
        self.assertEqual(int(item['last_result']['at']), now - 120)
        self.assertEqual((item['life']['source'], int(item['life']['at'])), ('plan', now - 120))
        # plan fini sans clôture : action lisible « clôture en cours », jamais « étape 3 sur 3 »
        self.plan(a, [('Inspecter la sauvegarde', True), ('Tester la 3D ARMv7', True)], next='Clôture : résumé et preuves', ts=now - 60)
        item = self.tb.get(a)
        self.assertEqual(item['detail'], 'clôture en cours : résumé et preuves')
        self.assertEqual(item['next_step'], ''); self.assertEqual(item['current'], 'Clôture : résumé et preuves')
        # clôture refusée : l'action dit le refus en français simple
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 1, 'completion_blocked_plan',
                 json.dumps({'code': 'proof_missing', 'done': 2, 'total': 2, 'remaining': []}), now - 30)
        item = self.tb.get(a)
        self.assertEqual(item['detail'], 'clôture refusée : une preuve manque, GONA la refait')
        self.assertEqual(item['current'], 'Clôture refusée : une preuve manque, GONA la refait.')   # l'action en cours dit le refus
        self.assertEqual(item['next_step'], '')

    def test_jalons_une_fois_par_rafale_dans_le_fil_d_origine_sans_repetition(self):
        now = int(time.time())
        sid = self.be.active_id()
        a = self.start('Mistral — banc du modèle sur B70', 'imac-mc-m1')
        self.sql("update tasks set status='running', current_run_id=1, worker_pid=NULL, last_heartbeat_at=? where id=?", now, a)
        self.plan(a, [('Contrôler les téléchargements', False), ('Lancer le banc', False)], next='Contrôler les téléchargements', ts=now - 30)
        self.assertEqual(self.tb.tick(now=now), 0)          # première observation : référence, aucun rejeu de l'historique
        self.assertEqual(self.notices(sid), [])
        # preuve vérifiée + étape cochée dans la même rafale : un seul message groupé, après 45 s de calme
        self.proof(a, 1, 'Intégrité prouvée : les quatre fichiers sont conformes.', ts=now + 5)
        self.plan(a, [('Contrôler les téléchargements', True), ('Lancer le banc', False)], next='Lancer le banc', ts=now + 6)
        self.assertEqual(self.tb.tick(now=now + 10), 0)
        self.assertEqual(self.notices(sid), [])
        self.assertEqual(self.tb.tick(now=now + 60), 1)
        ns = self.notices(sid); self.assertEqual(len(ns), 1)
        txt = ns[0]['text']
        self.assertEqual(ns[0]['kind'], 'jalon'); self.assertEqual(ns[0]['ref']['task'], a); self.assertEqual(ns[0]['ref']['state'], 'running')
        self.assertTrue(ns[0]['conversation'] == sid)
        self.assertIn('🟢', txt); self.assertIn('Mistral — banc du modèle sur B70', txt)
        self.assertIn('Premier résultat : Intégrité prouvée', txt)
        self.assertNotIn('Étape 1 sur 2', txt)              # la preuve de l'étape 1 porte déjà le constat : pas de doublon
        self.assertIn('Suite : Lancer le banc', txt)
        self.assertNotIn('?', txt); self.assertNotIn('%', txt)
        # rien de neuf, même après redémarrage du service : aucune répétition
        self.assertEqual(self.tb.tick(now=now + 70), 0); self.boot()
        self.assertEqual(self.tb.tick(now=now + 80), 0); self.assertEqual(self.tb.tick(now=now + 200), 0)
        self.assertEqual(len(self.notices(sid)), 1)
        # changement de piste (nouveau plan sans étape neuve) : message court « Nouvelle piste »
        self.plan(a, [('Armer le retour arrière', False), ('Relancer le banc', False)], next='Armer le retour arrière', ts=now + 210)
        self.assertEqual(self.tb.tick(now=now + 215), 0)
        self.assertEqual(self.tb.tick(now=now + 270), 1)
        ns = self.notices(sid); self.assertEqual(len(ns), 2)
        self.assertIn('🔧', ns[1]['text']); self.assertIn('Nouvelle piste : Armer le retour arrière', ns[1]['text'])
        self.assertEqual(self.tb.tick(now=now + 280), 0)     # même piste redite : rien
        self.assertEqual(len(self.notices(sid)), 2)

    def test_blocage_refus_pause_reprise_arrivent_une_seule_fois_et_vite(self):
        now = int(time.time())
        sid = self.be.active_id()
        a = self.start('Vice City', 'imac-mc-v1')
        self.sql("update tasks set status='running', current_run_id=1, last_heartbeat_at=? where id=?", now, a)
        self.plan(a, [('Inspecter la sauvegarde', True), ('Tester la 3D', False)], next='Tester la 3D', ts=now - 60)
        self.proof(a, 1, 'Sauvegarde inspectée : intacte.', ts=now - 59)
        self.tb.tick(now=now - 50)
        self.assertEqual(self.notices(sid), [])
        # clôture refusée : message immédiat (pas de calme à attendre pour une pause)
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 1, 'completion_blocked_plan',
                 json.dumps({'code': 'proof_missing', 'done': 2, 'total': 2, 'remaining': []}), now)
        self.assertEqual(self.tb.tick(now=now + 1), 1)
        ns = self.notices(sid); self.assertEqual(len(ns), 1)
        self.assertIn('Clôture refusée : une preuve manque, GONA la refait.', ns[0]['text'])
        self.assertEqual(ns[0]['ref']['state'], 'blocked')
        # blocage technique
        self.sql("update tasks set status='blocked', block_kind='transient' where id=?", a)
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 1, 'blocked',
                 json.dumps({'kind': 'transient', 'reason': 'Budget de tour épuisé : reste la fusion.'}), now + 5)
        self.assertEqual(self.tb.tick(now=now + 6), 1)
        ns = self.notices(sid); self.assertEqual(len(ns), 2)
        self.assertIn('En pause : budget de tours épuisé', ns[1]['text'])
        # reprise (run relancé)
        self.sql("update tasks set status='running', block_kind=NULL, last_heartbeat_at=? where id=?", now + 20, a)
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 2, 'claimed', json.dumps({}), now + 20)
        self.assertEqual(self.tb.tick(now=now + 21), 0)      # la reprise se groupe avec le nouveau plan qui suit
        self.assertEqual(self.tb.tick(now=now + 70), 1)
        ns = self.notices(sid); self.assertEqual(len(ns), 3)
        self.assertIn('▶️', ns[2]['text']); self.assertIn('Reprise', ns[2]['text'])
        # attente d'une décision dans « À toi » : phrase neutre, jamais la question dans le fil
        self.sql("update tasks set status='blocked', block_kind='needs_input' where id=?", a)
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 2, 'blocked',
                 json.dumps({'kind': 'needs_input', 'reason': 'Quelle version garder ?'}), now + 30)
        atoi.demander(a, 'Garder la version A du firmware ?', contexte='Oui = garde A ; non = garde B.', recommandation='oui')
        t0 = int(time.time())
        self.assertEqual(self.tb.tick(now=t0 + 1), 1)
        ns = self.notices(sid); self.assertEqual(len(ns), 4)
        self.assertIn('En attente de ta réponse dans l’onglet À toi.', ns[3]['text'])
        self.assertNotIn('Garder la version', ns[3]['text'])
        self.assertNotIn('Quelle version', ns[3]['text'])

    def test_jalon_reste_dans_le_fil_d_origine_et_les_autres_fils_intacts(self):
        now = int(time.time())
        sid = self.be.active_id()
        a = self.start('Mistral', 'imac-mc-iso')
        self.sql("update tasks set status='running', current_run_id=1, last_heartbeat_at=? where id=?", now, a)
        self.plan(a, [('Étape un', False), ('Étape deux', False)], next='Étape un', ts=now - 10)
        self.tb.tick(now=now - 5)
        other = self.new_conv()
        self.assertNotEqual(other, sid)
        self.proof(a, 1, 'Étape un validée sur le banc.', ts=now + 1)
        self.tb.tick(now=now + 2); self.tb.tick(now=now + 60)
        self.assertEqual(self.notices(other), [])
        self.assertEqual(len(self.notices(sid)), 1)
        self.assertIn('Premier résultat : Étape un validée sur le banc', self.notices(sid)[0]['text'])
        self.assertEqual(self.notices(self.be.active_id()), [])   # le fil actif est l'autre : aucune fuite

    def test_carte_hors_chat_et_carte_arretee_ne_produisent_aucun_jalon(self):
        now = int(time.time())
        sid = self.be.active_id()
        self.sql("insert into tasks(id,title,status,tenant,assignee,created_at) values('t_c0ffee01','Tâche cron','running','arpagona','gpt5',?)", now)
        self.plan('t_c0ffee01', [('Étape A', False)], next='Étape A', ts=now - 20)
        self.tb.tick(now=now - 10)
        self.proof('t_c0ffee01', 1, 'Étape A faite.', ts=now)
        self.tb.tick(now=now + 1); self.tb.tick(now=now + 60)
        self.assertEqual(self.notices(sid), [])
        b = self.start('Arrêtée', 'imac-mc-stop')
        self.sql("update tasks set status='running', current_run_id=1, last_heartbeat_at=? where id=?", now, b)
        self.plan(b, [('Étape A', False)], next='Étape A', ts=now - 20)
        self.tb.tick(now=now - 10)
        c = sqlite3.connect(self.chat); c.execute("update bg_tasks set stopped=1 where task=?", (b,)); c.commit(); c.close()
        self.proof(b, 1, 'Étape A faite.', ts=now)
        self.tb.tick(now=now + 1); self.tb.tick(now=now + 60)
        self.assertEqual(self.notices(sid), [])

    def test_chat_linked_dit_quelles_cartes_le_feed_ne_double_pas(self):
        a = self.start('A', 'imac-mc-link')
        self.assertEqual(self.tb.chat_linked().get(a), self.be.active_id())


    def test_reprise_manuelle_par_deblocage_annoncee_une_fois(self):
        now = int(time.time()); sid = self.be.active_id()
        a = self.start('Banc', 'imac-mc-unbl')
        self.tb.tick(now=now - 10)                      # référence (aucun rejeu)
        self.sql("update tasks set status='blocked', block_kind='transient' where id=?", a)
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", a, 'blocked',
                 json.dumps({'kind': 'transient', 'reason': 'Budget de tour épuisé.'}), now)
        self.assertEqual(self.tb.tick(now=now + 1), 1)
        self.sql("update tasks set status='ready', block_kind=NULL where id=?", a)
        self.sql("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)", a, 'unblocked', '{}', now + 10)
        self.assertEqual(self.tb.tick(now=now + 11), 0)   # reprise groupée avec la suite
        self.assertEqual(self.tb.tick(now=now + 70), 1)
        ns = self.notices(sid); self.assertEqual(len(ns), 2)
        self.assertIn('▶️', ns[1]['text']); self.assertIn('Reprise', ns[1]['text'])
        self.assertEqual(self.tb.tick(now=now + 80), 0); self.assertEqual(len(self.notices(sid)), 2)

    def test_reprise_apres_reponse_a_toi_ne_redit_pas_l_attente(self):
        # Incident Sunset (01/01/2027, t_fadbd0f9) : le jalon de reprise recopiait la suite du plan écrit AVANT le
        # blocage (« Reprise : En attente de la réponse de Thibaud dans À toi… ») alors que Thibaud venait de répondre.
        now = int(time.time()); sid = self.be.active_id()
        a = self.start('Sunset', 'imac-mc-atoi')
        self.sql("update tasks set status='running', current_run_id=1, last_heartbeat_at=? where id=?", now, a)
        self.tb.tick(now=now)                                  # référence : aucun rejeu de l'historique
        lot = atoi.demander(a, 'Valides-tu le rendu Sunset ?', contexte='Oui = PR et déploiement.', recommandation='oui')['lot']
        self.plan(a, [('Livrer la recette', True), ('Faire valider', False)],
                  next='En attente de la réponse de Thibaud dans À toi (lot %s) : validation du rendu' % lot, ts=now + 1)
        self.sql("update tasks set status='blocked', block_kind='needs_input' where id=?", a)
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 1, 'blocked',
                 json.dumps({'kind': 'needs_input', 'reason': 'Valides-tu le rendu Sunset ?'}), now + 2)
        self.assertEqual(self.tb.tick(now=now + 3), 1)
        ns = self.notices(sid); self.assertEqual(len(ns), 1)
        self.assertIn('En attente de ta réponse dans l’onglet À toi.', ns[0]['text'])
        self.assertNotIn('Suite : En attente de la réponse de Thibaud', ns[0]['text'])
        # Thibaud répond : la carte est débloquée puis relancée (le plan d'avant le blocage n'a pas changé)
        self.sql("update tasks set status='ready', block_kind='needs_input' where id=?", a)
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 1, 'unblocked', '{}', now + 40)
        self.assertEqual(self.tb.tick(now=now + 41), 0)         # la reprise se groupe avec la suite
        self.assertEqual(self.tb.tick(now=now + 100), 1)
        ns = self.notices(sid); self.assertEqual(len(ns), 2)
        txt = ns[1]['text']
        self.assertIn('▶️', txt); self.assertIn('Reprise après ta réponse dans À toi.', txt)
        self.assertNotIn('En attente de', txt); self.assertNotIn('attend', txt.lower()); self.assertNotIn('Suite :', txt)
        self.assertEqual(ns[1]['ref']['state'], 'running')
        # le worker relancé réécrit un plan APRÈS la reprise : la vraie suite s'affiche, une seule fois
        self.sql("update tasks set status='running', current_run_id=2, last_heartbeat_at=? where id=?", now + 110, a)
        self.plan(a, [('Livrer la recette', True), ('Faire valider', True), ('Pousser la branche', False)],
                  next='Pousser la branche', ts=now + 112, run=2)
        self.assertEqual(self.tb.tick(now=now + 115), 0)
        self.assertEqual(self.tb.tick(now=now + 175), 1)
        ns = self.notices(sid); self.assertEqual(len(ns), 3)
        self.assertIn('Suite : Pousser la branche', ns[2]['text'])
        self.assertNotIn('En attente de la réponse de Thibaud', ns[2]['text'])
        self.assertEqual(self.tb.tick(now=now + 185), 0); self.assertEqual(len(self.notices(sid)), 3)
        # redémarrage du service : rien n'est rejoué
        self.boot(); self.assertEqual(self.tb.tick(now=now + 195), 0); self.assertEqual(len(self.notices(sid)), 3)

    def test_reprise_d_une_carte_sans_attente_a_toi_garde_sa_suite_fraiche(self):
        now = int(time.time()); sid = self.be.active_id()
        a = self.start('Banc', 'imac-mc-suite')
        self.sql("update tasks set status='running', current_run_id=1, last_heartbeat_at=? where id=?", now, a)
        self.tb.tick(now=now)
        self.plan(a, [('Inspecter', True), ('Relancer', False)], next='Relancer le banc', ts=now + 1)
        self.sql("update tasks set status='blocked', block_kind='transient' where id=?", a)
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 1, 'blocked',
                 json.dumps({'kind': 'transient', 'reason': 'Budget de tour épuisé.'}), now + 2)
        self.assertEqual(self.tb.tick(now=now + 3), 1)
        # reprise : le plan a été réécrit après le déblocage → sa suite est annoncée
        self.sql("update tasks set status='ready', block_kind=NULL where id=?", a)
        self.sql("insert into task_events(task_id,run_id,kind,payload,created_at) values(?,?,?,?,?)", a, 1, 'unblocked', '{}', now + 20)
        self.plan(a, [('Inspecter', True), ('Relancer', False)], next='Relancer le banc', ts=now + 25)
        self.assertEqual(self.tb.tick(now=now + 30), 0)
        self.assertEqual(self.tb.tick(now=now + 90), 1)
        ns = self.notices(sid); self.assertEqual(len(ns), 2)
        self.assertIn('Reprise : Relancer le banc', ns[1]['text'])

    def test_base_indisponible_au_posting_aucune_perte_aucun_doublon(self):
        now = int(time.time()); sid = self.be.active_id()
        a = self.start('Banc', 'imac-mc-err')
        self.sql("update tasks set status='running', current_run_id=1, last_heartbeat_at=? where id=?", now, a)
        self.plan(a, [('Étape A', False)], next='Étape A', ts=now - 10)
        self.tb.tick(now=now - 5)
        self.proof(a, 1, 'Étape A validée sur le banc.', ts=now)
        self.tb.tick(now=now + 1)
        real, calls = self.be.commit_feed, {'n': 0}

        def flaky(notices, cursors):
            calls['n'] += 1
            if calls['n'] == 1:
                raise RuntimeError('base verrouillée')
            return real(notices, cursors)

        with patch.object(self.be, 'commit_feed', side_effect=flaky):
            with self.assertRaises(RuntimeError):
                self.tb.tick(now=now + 60)              # la passe échoue, le jalon reste en attente
            self.assertEqual(self.tb.tick(now=now + 65), 1)   # la passe suivante le poste une fois
        self.assertEqual(len(self.notices(sid)), 1)
        self.assertEqual(self.tb.tick(now=now + 70), 0); self.assertEqual(len(self.notices(sid)), 1)

    def test_rafale_longue_compactee_les_resultats_d_abord(self):
        now = int(time.time()); sid = self.be.active_id()
        a = self.start('Banc', 'imac-mc-cap')
        self.sql("update tasks set status='running', current_run_id=1, last_heartbeat_at=? where id=?", now, a)
        self.plan(a, [('Étape A', False), ('Étape B', False), ('Étape C', False)], next='Étape A', ts=now - 10)
        self.tb.tick(now=now - 5)
        for i, txt in enumerate(['Constat un sur le banc.', 'Constat deux sur le banc.', 'Constat trois sur le banc.',
                                 'Constat quatre sur le banc.', 'Constat cinq sur le banc.']):
            self.proof(a, 1, txt, ts=now + i)
        self.plan(a, [('Étape A', True), ('Étape B', True), ('Étape C', True)], next='Clôture', ts=now + 10)
        self.tb.tick(now=now + 12)
        self.assertEqual(self.tb.tick(now=now + 70), 1)
        ns = self.notices(sid); self.assertEqual(len(ns), 1)
        txt = ns[0]['text']
        bullets = [l for l in txt.split('\n') if l.startswith('• ')]
        self.assertEqual(len(bullets), tasks.BULLETS_MAX + 1, txt)     # une ligne « … N plus tôt » + BULLETS_MAX lignes
        self.assertTrue(bullets[0].startswith('• … 3 jalons plus tôt'), bullets[0])
        self.assertEqual(sum('Constat' in b for b in bullets[1:]), tasks.BULLETS_MAX - 1)   # les constats d'abord
        self.assertEqual(txt.count('Premier résultat'), 1)
        self.assertLess(len(txt.split('\n')), 8)

if __name__ == '__main__':
    unittest.main()
