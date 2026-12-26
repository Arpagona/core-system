"""Onglet Comptes rendus : classement par provenance, vrais chemins cron, [SILENT], pas de doublon ni de miroir."""
import json, os, sqlite3, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backend_api, feed, reports

CRON = """create table executions(id text primary key, job_id text, source text, status text, started_at text, finished_at text,
  error text, delivery_outcome text)"""
KANBAN = """create table tasks(id text primary key, title text, result text, block_kind text, status text);
create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);"""
STATE = """create table async_delegations(delegation_id text primary key, origin_session text, state text, dispatched_at real,
  completed_at real, result_json text, task_json text);"""


class Stub:
    def __init__(self): self.inputs = []; self.n = 0
    def start_run(self, text, session, key, **kw): self.inputs.append(text); self.n += 1; return 'run_%d' % self.n
    def events(self, rid): return iter(())
    def status(self, rid): return {'status': 'completed', 'output': 'ok'}
    def steer(self, *a, **k): return {'accepted': False}


def iso(t): return time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime(t))


class ReportsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); t = Path(self.tmp.name); self.t = t
        self.cr = t / 'executions.db'; c = sqlite3.connect(self.cr); c.executescript(CRON); c.commit(); c.close()
        self.kb = t / 'kanban.db'; k = sqlite3.connect(self.kb); k.executescript(KANBAN); k.commit(); k.close()
        self.st = t / 'state.db'; s = sqlite3.connect(self.st); s.executescript(STATE); s.commit(); s.close()
        (t / 'out').mkdir()
        (t / 'jobs.json').write_text(json.dumps({'jobs': [
            {'id': 'jb', 'name': 'GONA — brief du jour', 'deliver': 'telegram:1'},
            {'id': 'jr', 'name': 'Revue du soir', 'deliver': 'local'}]}))
        self.stub = Stub(); self.be = backend_api.ApiBackend(t / 'chat.db', self.stub, 'gpt5')
        self.mirrored = []; self.be.mirror = lambda *a: self.mirrored.append(a)
        self.rep = reports.Reports(self.be, self.cr, t / 'jobs.json', t / 'out')
        self.feed = feed.Feed(self.be, lambda: [('default', self.kb)], self.st, self.cr, t / 'jobs.json'); self.feed.reports = self.rep
        self.be.card_reader = lambda board, task: feed.card_report(self.kb, task)

    def tearDown(self):
        # Les fils de réponse lancés par send() écrivent dans chat.db : on les laisse finir avant d'effacer le dossier jetable.
        deadline = time.time() + 10
        while time.time() < deadline and any((v or {}).get('running') for v in list(self.be._live.values())): time.sleep(0.02)
        self.tmp.cleanup()

    def run_cron(self, job, body, outcome='delivered', status='completed', error=None, when=None, write=True):
        now = when or time.time(); eid = 'ex%d' % (now * 1000)
        if write:
            d = self.t / 'out' / job; d.mkdir(exist_ok=True)
            (d / (time.strftime('%Y-%m-%d_%H-%M-%S', time.localtime(now)) + '.md')).write_text(
                '# Cron Job\n\n## Prompt\n\nconsigne-secrete\n\n## Response\n\n%s\n' % body)
        c = sqlite3.connect(self.cr)
        c.execute('insert into executions values(?,?,?,?,?,?,?,?)', (eid, job, 'builtin', status, iso(now), iso(now), error, outcome))
        c.commit(); c.close(); return eid

    def kanban_event(self, tid, kind, payload=None, block_kind=None):
        k = sqlite3.connect(self.kb)
        k.execute('insert or ignore into tasks values(?,?,?,?,?)', (tid, 'Carte ' + tid, 'Fait.', block_kind, 'done'))
        k.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (tid, kind, json.dumps(payload or {}), int(time.time())))
        k.commit(); k.close()

    def chat(self): return self.be.messages(self.be.active_id())['messages']

    # -- vrais chemins cron ---------------------------------------------------
    def test_delivered_brief_is_imported_with_content_and_provenance(self):
        self.rep.poll()                                   # premier passage : curseur posé
        eid = self.run_cron('jb', 'Brief : **3 points**.\n❓ Valider ?')
        self.assertEqual(self.feed.poll_once(), 0)
        it = self.be.reports_list()['items'][0]
        self.assertEqual((it['key'], it['type'], it['channel'], it['state']), ('cron:' + eid, 'brief', 'telegram', 'done'))
        self.assertIn('3 points', it['text']); self.assertNotIn('consigne-secrete', it['text'])
        self.assertEqual(self.rep.poll(), 0)              # idempotent
        self.assertEqual(len(self.be.reports_list()['items']), 1)
        self.assertEqual([m for m in self.chat() if m['role'] == 'notice'], [])   # jamais dans le dialogue

    def test_silent_runs_are_never_imported(self):
        self.rep.poll()
        self.run_cron('jb', '[SILENT]', outcome='suppressed')        # supprimé par le planificateur
        self.run_cron('jr', '[SILENT]', outcome='delivered', when=time.time() + 1)   # défense : marqueur dans une sortie livrée
        self.run_cron('jr', 'Rien\n[SILENT]', when=time.time() + 2)
        self.rep.poll()
        self.assertEqual(self.be.reports_list(empty=True)['total'], 0)
        with self.be._db() as c: self.assertEqual(c.execute("select count(*) from reports where kind!='ignored'").fetchone()[0], 0)

    def test_failed_cron_has_one_entry_even_with_feed_notice(self):
        self.feed.poll_once()
        eid = self.run_cron('jb', '', status='failed', error='HTTP 403: OAuth', write=False)
        self.feed.poll_once()
        items = self.be.reports_list()['items']
        self.assertEqual([i['key'] for i in items], ['cron:' + eid])
        self.assertEqual(items[0]['type'], 'cron_alert'); self.assertIn('403', items[0]['text'])

    def test_history_is_backfilled_once_identified_and_not_shown_to_agent(self):
        old = time.time() - 5 * 86400
        self.run_cron('jb', 'Brief ancien', when=old)
        self.run_cron('jr', 'x', when=old + 5, write=False)     # sortie purgée : identifié, sans contenu
        self.rep.poll()
        r = self.be.reports_list(); self.assertEqual(r['total'], 1); self.assertEqual(r['empty'], 1)
        self.assertEqual(self.be.reports_list(empty=True)['total'], 2)
        self.be.send(self.be.active_id(), 'Salut', 's1')
        deadline = time.time() + 5
        while not self.stub.inputs and time.time() < deadline: time.sleep(0.05)
        self.assertEqual(self.stub.inputs[0], 'Salut')            # l'historique n'entre pas dans le contexte

    def test_new_report_reaches_agent_context_once(self):
        self.rep.poll(); self.run_cron('jb', 'Point 1 : tel rapport.'); self.rep.poll()
        self.be.send(self.be.active_id(), 'ok pour le point 1', 's1')
        deadline = time.time() + 5
        while not self.stub.inputs and time.time() < deadline: time.sleep(0.05)
        self.assertIn('Point 1 : tel rapport', self.stub.inputs[0]); self.assertTrue(self.stub.inputs[0].rstrip().endswith('ok pour le point 1'))
        while self.be.reply(self.be.active_id(), 's1')['state'] != 'ready': time.sleep(0.05)
        self.be.send(self.be.active_id(), 'merci', 's2')
        deadline = time.time() + 5
        while len(self.stub.inputs) < 2 and time.time() < deadline: time.sleep(0.05)
        self.assertEqual(self.stub.inputs[1], 'merci')

    def test_two_runs_of_same_job_get_their_own_output_file(self):
        self.rep.poll(); now = time.time()
        a = self.run_cron('jb', 'Brief A', when=now); self.run_cron('jb', '[SILENT]', outcome='suppressed', when=now + 2)
        self.rep.poll()
        self.assertEqual([i['text'] for i in self.be.reports_list()['items']], ['Brief A'])

    def test_no_telegram_mirror_for_cron_reports(self):
        self.rep.poll(); self.run_cron('jb', 'Rapport'); self.rep.poll(); self.feed.poll_once()
        self.assertEqual(self.mirrored, [])          # le cron a déjà livré : un miroir ferait un doublon

    # -- classement par provenance -------------------------------------------
    def test_kanban_done_goes_to_tab_waiting_stays_in_chat(self):
        self.feed.poll_once()
        self.kanban_event('t_aaaaaaaa', 'completed'); self.kanban_event('t_bbbbbbbb', 'blocked', {'kind': 'needs_input', 'reason': 'Quel choix ?'}, 'needs_input')
        self.kanban_event('t_cccccccc', 'blocked', {'reason': 'accès'}, 'capability')
        self.feed.poll_once()
        tab = {i['task'] for i in self.be.reports_list()['items']}; chat = {m['ref']['task'] for m in self.chat() if m['role'] == 'notice'}
        self.assertEqual(tab, {'t_aaaaaaaa'}); self.assertEqual(chat, {'t_bbbbbbbb', 't_cccccccc'})
        self.assertEqual(tab & chat, set())          # jamais dupliqué

    def test_human_exchanges_never_move_even_if_they_are_reports(self):
        sid = self.be.active_id()
        self.be._enqueue = lambda *a, **k: None    # aucun moteur : sinon un fil de réponse ajoute 'ok' au fil à un instant imprévisible
        self.be.send(sid, '**Compte rendu** de la semaine : brief, rapport, alerte cron', 'h1')
        self.be.send(sid, 'Colle ici le rapport du soir', 'h2', origin='tg')    # message Telegram de Thibaud
        with self.be._db() as c:
            c.execute("insert into messages(conv,role,text,ts) values(?,?,?,?)", (sid, 'assistant', 'Voici le rapport demandé : ...', time.time()))
        self.assertEqual(self.be.reports_list()['total'], 0)
        self.assertEqual([m['role'] for m in self.chat()], ['user', 'user', 'assistant'])

    def test_delegation_goes_to_tab_and_history_is_kept(self):
        self.feed.poll_once()
        s = sqlite3.connect(self.st); now = time.time()
        s.execute('insert into async_delegations values(?,?,?,?,?,?,?)', ('d1', 'o', 'completed', now, now, json.dumps({'results': [{'status': 'completed', 'summary': 'Fini'}]}), json.dumps({'goal': 'Analyse'})))
        s.commit(); s.close(); self.feed.poll_once()
        self.assertEqual([i['type'] for i in self.be.reports_list()['items']], ['delegation'])
        with self.be._db() as c: self.assertEqual(c.execute("select count(*) from messages where role='notice'").fetchone()[0], 1)  # conservé

    def test_filter_and_pagination(self):
        self.rep.poll(); now = time.time()
        for i in range(5): self.run_cron('jb' if i % 2 == 0 else 'jr', 'rapport %d' % i, when=now + i)
        self.rep.poll()
        r = self.be.reports_list(limit=2); self.assertEqual((len(r['items']), r['more']), (2, True))
        r2 = self.be.reports_list(limit=2, before=r['next_before']); self.assertEqual(len(r2['items']), 2)
        self.assertEqual(self.be.reports_list(kind='brief')['counts']['brief'], 3)
        self.assertTrue(all(i['type'] == 'brief' for i in self.be.reports_list(kind='brief')['items']))

    # -- carte terminée : résultat d'abord, brief à part (06/12/2026) -------------
    def card(self, tid, result=None, body='BRIEF-SECRET-CONSIGNE', summary=None, run_summary=None):
        k = sqlite3.connect(self.kb)
        k.execute('drop table tasks'); k.execute('create table tasks(id text primary key, title text, result text, block_kind text, status text, body text)')
        k.execute('create table if not exists task_runs(id integer primary key, task_id text, summary text)')
        k.execute('insert into tasks values(?,?,?,?,?,?)', (tid, 'Carte ' + tid, result, None, 'done', body))
        if run_summary: k.execute('insert into task_runs(task_id,summary) values(?,?)', (tid, run_summary))
        k.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (tid, 'completed', json.dumps({'summary': summary} if summary else {}), int(time.time())))
        k.commit(); k.close()

    def report_of(self, tid):
        self.feed.poll_once()
        return next(i for i in self.be.reports_list()['items'] if i['task'] == tid)

    def test_done_card_shows_full_result_read_live_not_frozen_notice(self):
        self.feed.poll_once()
        self.card('t_11111111', result='Conclusion : on garde.\n\n# Détail\nligne ' * 1 + 'x' * 3000, summary='Résumé court')
        it = self.report_of('t_11111111')
        self.assertEqual(it['report']['state'], 'result')
        self.assertTrue(it['report']['content'].startswith('Conclusion : on garde.'))
        self.assertGreater(len(it['report']['content']), 3000)
        self.assertNotIn('BRIEF', it['report']['content'])
        self.assertEqual(it['report']['brief'], 'BRIEF-SECRET-CONSIGNE')       # brief séparé
        # réparation a posteriori : le résultat édité après l'événement apparaît sans nouvelle notice
        k = sqlite3.connect(self.kb); k.execute("update tasks set result='Conclusion : version corrigée.'"); k.commit(); k.close()
        self.assertEqual(next(i for i in self.be.reports_list()['items'] if i['task'] == 't_11111111')['report']['content'], 'Conclusion : version corrigée.')

    def test_done_card_without_result_falls_back_to_summary_never_to_brief(self):
        self.feed.poll_once()
        self.card('t_22222222', result=None, summary='Livré : PR 12 fusionnée.')
        r = self.report_of('t_22222222')['report']
        self.assertEqual((r['state'], r['content']), ('summary', 'Livré : PR 12 fusionnée.'))
        self.feed.poll_once()
        self.card('t_33333333', result='', summary=None, run_summary='Résumé du dernier essai')
        self.assertEqual(self.report_of('t_33333333')['report']['content'], 'Résumé du dernier essai')

    def test_done_card_without_any_content_is_marked_absent_not_filled_with_brief(self):
        self.feed.poll_once()
        self.card('t_44444444', result=None, summary=None)
        r = self.report_of('t_44444444')['report']
        self.assertEqual((r['state'], r['content']), ('absent', ''))
        self.assertEqual(r['brief'], 'BRIEF-SECRET-CONSIGNE')

    def test_summary_precedes_result_that_does_not_open_with_a_conclusion(self):
        self.feed.poll_once()
        self.card('t_55555555', result='# Rapport\nDétails.', summary='On garde la config.')
        r = self.report_of('t_55555555')['report']
        self.assertEqual(r['conclusion'], 'On garde la config.')

    def test_secrets_are_redacted_in_report_and_brief(self):
        self.feed.poll_once()
        self.card('t_66666666', result='Clé sk-abc...6789 ok', body='token sk-abc...6789')
        r = self.report_of('t_66666666')['report']
        self.assertNotIn('abcdefghijklmnopqrstuvwxyz0123456789', r['content'] + r['brief'])

    # -- pagination limitée à la source (23/12/2026) : 10 par page, 20 au plus ----------------
    def many_cards(self, n=25):
        k = sqlite3.connect(self.kb)
        k.execute('drop table if exists tasks'); k.execute('create table tasks(id text primary key, title text, result text, block_kind text, status text, body text)')
        k.execute('create table if not exists task_runs(id integer primary key, task_id text, summary text)')
        k.commit(); k.close()
        self.feed.poll_once()
        for i in range(n):
            tid = 't_%08x' % (0x10000000 + i)
            k = sqlite3.connect(self.kb)
            k.execute('insert into tasks values(?,?,?,?,?,?)', (tid, 'Carte ' + tid, 'Rapport complet numéro %d. ' % i + 'détail ' * 20, None, 'done', 'BRIEF-SECRET'))
            k.execute('insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)', (tid, 'completed', '{}', int(time.time())))
            k.commit(); k.close()
        self.feed.poll_once()

    def test_first_page_is_ten_from_source_even_if_limit_asks_more(self):
        self.many_cards(25)
        calls = []
        read = self.be.card_reader
        self.be.card_reader = lambda board, task: calls.append(task) or read(board, task)
        r = self.be.reports_list(limit=40)
        self.assertEqual(len(r['items']), 10)
        self.assertEqual(r['page'], 1); self.assertEqual(r['page_size'], 10); self.assertEqual(r['max_pages'], 2)
        self.assertTrue(r['more']); self.assertIsNotNone(r['next_cursor']); self.assertIsNotNone(r['next_before'])
        self.assertEqual(len(calls), 10)                 # seules les cartes de la page sont relues, pas les 25
        self.assertEqual(r['total'], 25)
        # texte complet de la page (jamais tronqué à l'index)
        self.assertTrue(all(len(i['text']) > 48 for i in r['items']))
        self.assertTrue(all(i['report']['state'] == 'result' for i in r['items']))

    def test_second_page_on_demand_ten_items_then_never_a_third(self):
        self.many_cards(25)
        calls = []
        read = self.be.card_reader
        self.be.card_reader = lambda board, task: calls.append(task) or read(board, task)
        r1 = self.be.reports_list(limit=40)
        r2 = self.be.reports_list(limit=40, cursor=r1['next_cursor'])
        self.assertEqual(len(r2['items']), 10)
        self.assertEqual(r2['page'], 2)
        self.assertEqual(len(calls), 20)                 # 10 pour la page 1, 10 pour la page 2
        k1 = [i['key'] for i in r1['items']]; k2 = [i['key'] for i in r2['items']]
        self.assertEqual(len(set(k1 + k2)), 20)          # aucune clé en double entre les pages
        self.assertFalse(r2['more']); self.assertIsNone(r2['next_cursor'])
        order = [(-i['ts'], i['key']) for i in r1['items'] + r2['items']]
        self.assertEqual(order, sorted(order))           # ordre stable (date puis clé)
        # curseur bricolé vers une 3e page : rien, jamais de troisième page
        r3 = self.be.reports_list(limit=10, cursor=backend_api._report_cursor_encode(r2['items'][-1]['ts'], r2['items'][-1]['key'], page=3))
        self.assertEqual((r3['items'], r3['more'], r3['next_cursor']), ([], False, None))
        # curseur illisible : rien non plus, aucune donnée devinée
        r4 = self.be.reports_list(cursor='!!!pas-un-curseur')
        self.assertEqual((r4['items'], r4['more']), ([], False))

    def test_legacy_before_still_opens_second_page_without_third(self):
        self.many_cards(25)
        r1 = self.be.reports_list(limit=10)
        r2 = self.be.reports_list(limit=10, before=r1['next_before'])
        self.assertEqual(len(r2['items']), 10)
        self.assertFalse(r2['more']); self.assertIsNone(r2['next_cursor'])
        self.assertTrue(set(i['key'] for i in r1['items']).isdisjoint(i['key'] for i in r2['items']))

    def test_direct_link_by_key_serves_one_old_entry_with_full_text(self):
        self.many_cards(25)
        r1 = self.be.reports_list(limit=10)
        r2 = self.be.reports_list(limit=10, cursor=r1['next_cursor'])
        oldest_key = r2['items'][-1]['key']
        target = self.be.reports_list(key=oldest_key)
        self.assertEqual(len(target['items']), 1)
        self.assertEqual(target['items'][0]['key'], oldest_key)
        self.assertIn('Rapport complet', target['items'][0]['report']['content'])
        self.assertEqual(target['items'][0]['report']['state'], 'result')
        self.assertGreater(len(target['items'][0]['text']), 48)
        self.assertEqual(self.be.reports_list(key='inconnue')['items'], [])

    def test_light_index_never_reads_full_text_or_cards(self):
        self.many_cards(15)
        calls = []
        self.be.card_reader = lambda board, task: calls.append(task) or {'state': 'absent', 'content': ''}
        items = self.be._report_items(light=True)
        self.assertEqual(calls, [])                      # l'index léger ne relit aucune carte
        self.assertTrue(all(len(i['text']) <= backend_api.REPORT_TEXT_PREFIX for i in items.values()))
        page = self.be.reports_list(limit=10)
        self.assertEqual(len(calls), 10)                 # une seule page complétée
        self.assertTrue(all(len(i['text']) > 48 for i in page['items']))
        self.assertEqual(len(self.be.report_index()), 15)   # pastilles : rapides, sans contenu complet

    def mark_sources_seen(self):
        with self.be._db() as c:
            c.execute("update messages set seen=1 where role='notice'")
            c.execute("update reports set seen=1")

    def two_marked_reports(self):
        self.many_cards(2)
        k = sqlite3.connect(self.kb)
        k.execute("update tasks set result=? where id='t_10000000'", (
            "## À retenir\n- Résultat : ALPHA-UNIQUE fait.\n- Impact : rien d'autre.\n\n## Détails\nBODY-ALPHA.\n",))
        k.execute("update tasks set result=? where id='t_10000001'", (
            "## À retenir\n- Résultat : BETA-UNIQUE constaté.\n- Impact : à savoir.\n\n## Détails\nBODY-BETA.\n",))
        k.commit(); k.close()
        by_task = {i['task']: i for i in self.be.reports_list()['items']}
        return by_task['t_10000000']['key'], by_task['t_10000001']['key']

    def test_a_retenir_present_for_cards_and_cron_reports(self):
        self.many_cards(2)
        k = sqlite3.connect(self.kb)
        k.execute("update tasks set result=? where id='t_10000000'", (
            "## À retenir\n- Résultat : ALPHA-UNIQUE fait.\n- Impact : rien d'autre.\n\n## Détails\nDétail complet ALPHA.\n",))
        k.execute("update tasks set result=? where id='t_10000001'", (
            "## Bilan — carte t_10000001 (23/12/2026)\n\nBETA-UNIQUE : 118 paquets en retard, sauvegarde absente.\n",))
        k.commit(); k.close()
        items = self.be.reports_list()['items']
        by_task = {i['task']: i for i in items}
        a = by_task['t_10000000']; b = by_task['t_10000001']
        self.assertEqual(a['report']['a_retenir']['source'], 'explicit')
        self.assertIn('ALPHA-UNIQUE', a['a_retenir']['points'][0]['text'])
        self.assertEqual(a['a_retenir'], a['report']['a_retenir'])
        self.assertEqual(b['report']['a_retenir']['source'], 'derive')
        btexts = ' '.join(p['text'] for p in b['a_retenir']['points'])
        self.assertIn('BETA-UNIQUE', btexts)
        self.assertNotIn('23/12/2026', btexts)
        self.rep.poll(); self.run_cron('jb', 'Brief test : 3 actions à suivre.'); self.rep.poll()
        cr = [i for i in self.be.reports_list()['items'] if i['type'] == 'brief']
        self.assertTrue(cr)
        self.assertTrue(cr[0].get('a_retenir'))

    def test_report_reply_context_is_single_report_validated_and_bounded(self):
        ka, kb = self.two_marked_reports()
        ctx = self.be.report_reply_context(ka)
        self.assertEqual(ctx['key'], ka)
        self.assertIn('Carte t_10000000', ctx['title'])
        self.assertIn('[Réponse de Thibaud au compte rendu « Carte t_10000000 »', ctx['context'])
        self.assertIn('ALPHA-UNIQUE', ctx['context'])
        self.assertNotIn('BETA-UNIQUE', ctx['context'])
        self.assertNotIn('BODY-BETA', ctx['context'])
        self.assertLess(len(ctx['context']), 2600)
        for bad in ('inconnu', '', 'a b', 'x\n', None, 123, 'x' * 201):
            with self.assertRaises(ValueError):
                self.be.report_reply_context(bad)

    def test_reply_to_report_gives_agent_the_right_context_without_cross_leak(self):
        ka, kb = self.two_marked_reports()
        self.mark_sources_seen()
        sid = self.be.active_id()
        r = self.be.send(sid, 'Peux-tu préciser l’impact ?', 's1', reply_report={'key': ka})
        self.assertTrue(r['ok'])
        deadline = time.time() + 5
        while not self.stub.inputs and time.time() < deadline:
            time.sleep(0.02)
        inp = self.stub.inputs[0]
        self.assertIn('ALPHA-UNIQUE', inp)
        self.assertIn('[Réponse de Thibaud au compte rendu', inp)
        self.assertIn("[Message de l'utilisateur]\nPeux-tu préciser l’impact ?", inp)
        self.assertNotIn('BETA-UNIQUE', inp)
        self.assertNotIn('BODY-BETA', inp)
        msgs = [m for m in self.chat() if m.get('submission') == 's1' and m.get('role') == 'user']
        self.assertEqual(msgs[0]['text'], 'Peux-tu préciser l’impact ?')     # bulle = texte de Thibaud seul
        self.assertEqual(msgs[0]['reply_report']['key'], ka)
        self.assertIn('Carte t_10000000', msgs[0]['reply_report']['title'])
        # référence inconnue : refus avant tout message ou lancement
        n = len(self.chat()); runs = len(self.stub.inputs)
        with self.assertRaises(ValueError):
            self.be.send(sid, 'texte', 's2', reply_report={'key': 'inconnu'})
        self.assertEqual(len(self.chat()), n)
        self.assertEqual(len(self.stub.inputs), runs)

    def test_reply_to_report_steered_carries_same_bounded_context(self):
        ka, kb = self.two_marked_reports()
        self.mark_sources_seen()
        sid = self.be.active_id()
        self.be._live[sid] = {'running': True, 'text': '', 'run_id': 'run_encours', 'sub': 'sbu_old'}
        seen = []
        def steer(rid, text):
            seen.append((rid, text)); return {'accepted': True}
        self.stub.steer = steer
        r = self.be.send(sid, 'Et pour le web ?', 's_steer', reply_report={'key': ka})
        self.assertEqual(r.get('state'), 'steered')
        self.assertEqual(seen[0][0], 'run_encours')
        msg = seen[0][1]
        self.assertIn('[Réponse de Thibaud au compte rendu « Carte t_10000000 »', msg)
        self.assertIn('ALPHA-UNIQUE', msg)
        self.assertNotIn('BETA-UNIQUE', msg)
        self.assertIn("[Message de l'utilisateur]\nEt pour le web ?", msg)
        msgs = [m for m in self.chat() if m.get('submission') == 's_steer' and m.get('role') == 'user']
        self.assertEqual(msgs[0]['text'], 'Et pour le web ?')
        self.assertEqual(msgs[0]['reply_report']['key'], ka)


if __name__ == '__main__':
    unittest.main()
