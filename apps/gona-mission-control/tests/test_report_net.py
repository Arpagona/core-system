"""Rapport complet dans chaque carte terminée : filet à la clôture, lecture de repli, rattrapage."""
import json, sqlite3, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import backend_api, feed, report_net, tasks

DDL = """create table tasks(id text primary key, title text, body text, result text, block_kind text, status text, completed_at integer);
create table task_events(id integer primary key autoincrement, task_id text, run_id integer, kind text, payload text, created_at integer);
create table task_comments(id integer primary key, task_id text, author text, body text, created_at integer);"""

REPORT = '# Recherche d\'emploi : 3 CV + 3 flux\n\n## Conclusion\n46 offres, 3 CV, 9 lettres.\n\n' + 'Détail du flux A.\n' * 80
SUMMARY = "3 CV d'une page (PDF+DOCX), 3 narratifs, 9 lettres brouillon, tracker de 46 offres et rapport daté livrés. Rien envoyé."


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / 'home'
        (self.home / 'profile/reports').mkdir(parents=True)
        (self.home / 'profile/documents').mkdir()
        self.db = Path(self.tmp.name) / 'kanban.db'
        self.k = sqlite3.connect(self.db)
        self.k.executescript(DDL)
        self.k.commit()

    def tearDown(self):
        self.k.close()
        self.tmp.cleanup()

    def write(self, rel, text):
        p = self.home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')
        return str(p)

    def card(self, tid='t_489d47b9', result='', status='done', artifacts=(), summary=SUMMARY, body='Brief du lancement'):
        self.k.execute('insert into tasks(id,title,body,result,status,completed_at) values(?,?,?,?,?,?)',
                       (tid, 'Recherche d\'emploi', body, result, status, int(time.time())))
        payload = {'result_len': len(result), 'summary': summary, 'artifacts': list(artifacts)}
        self.k.execute("insert into task_events(task_id,kind,payload,created_at) values(?,?,?,?)",
                       (tid, 'completed', json.dumps(payload), int(time.time())))
        self.k.commit()
        return tid

    def comment(self, tid, body, author='gona'):
        self.k.execute('insert into task_comments(task_id,author,body,created_at) values(?,?,?,?)', (tid, author, body, 1))
        self.k.commit()

    def report(self, tid):
        return feed.card_report(str(self.db), tid, home=self.home)


class T489d47b9(Base):
    """Cas réel : result vide, résumé court, rapport complet seulement dans reports/*.md."""

    def setUp(self):
        super().setUp()
        self.md = self.write('profile/reports/2026-12-12-recherche-emploi-3-flux.md', REPORT)
        self.csv = self.write('profile/documents/tracker.csv', 'a,b\n1,2\n')
        self.tid = self.card(artifacts=[self.csv, self.md])   # le .md n'est volontairement pas le premier artifact

    def test_reading_falls_back_to_the_artifact_report_not_the_summary(self):
        r = self.report(self.tid)
        self.assertEqual(r['state'], 'result')
        self.assertEqual(r['from'], 'fichier')
        self.assertEqual(r['content'], REPORT.strip())
        self.assertEqual(r['conclusion'], SUMMARY)
        self.assertGreater(len(r['content']), 1000)

    def test_safety_net_writes_one_comment_with_full_report_then_nothing(self):
        calls = []
        w = lambda board, tid, text: calls.append((board, tid, text))
        d = report_net.ensure(self.db, 'gona', self.tid, w, home=self.home)
        self.assertEqual(d['action'], 'copy')
        self.assertEqual(len(calls), 1)
        board, tid, text = calls[0]
        self.assertEqual((board, tid), ('gona', 't_489d47b9'))
        self.assertTrue(text.startswith('RAPPORT COMPLET (copie de ' + report_net.short_path(self.md, self.home) + ')'))
        self.assertIn('Détail du flux A.', text)
        self.comment(self.tid, text, 'mc-rapport')   # ce que la CLI aurait enregistré
        d2 = report_net.ensure(self.db, 'gona', self.tid, w, home=self.home)
        self.assertEqual(d2['action'], 'skip')
        self.assertEqual(len(calls), 1, 'pas de doublon')

    def test_comment_written_by_gona_by_hand_also_blocks_duplicates(self):
        self.comment(self.tid, 'RAPPORT COMPLET (copie de ~/.hermes/profiles/gpt5/reports/2026-12-12-recherche-emploi-3-flux.md)\n\n' + REPORT)
        calls = []
        d = report_net.ensure(self.db, 'gona', self.tid, lambda *a: calls.append(a), home=self.home)
        self.assertEqual((d['action'], calls), ('skip', []))
        r = self.report(self.tid)
        self.assertEqual((r['state'], r['from']), ('result', 'commentaire'))
        self.assertTrue(r['content'].startswith('# Recherche'))


class Reading(Base):
    def test_result_long_is_never_replaced(self):
        long = 'Rapport écrit dans result. ' * 30
        tid = self.card(result=long, artifacts=[self.write('profile/reports/x.md', REPORT)])
        r = self.report(tid)
        self.assertEqual((r['from'], r['content']), ('result', long.strip()))
        d = report_net.ensure(self.db, 'gona', tid, lambda *a: self.fail('écriture inattendue'), home=self.home)
        self.assertEqual(d['action'], 'skip')

    def test_short_result_becomes_conclusion_and_report_comes_first(self):
        tid = self.card(result='Terminé, voir le rapport.', artifacts=[self.write('profile/reports/x.md', REPORT)])
        r = self.report(tid)
        self.assertEqual(r['from'], 'fichier')
        self.assertEqual(r['conclusion'], 'Terminé, voir le rapport.')

    def test_comment_beats_artifact(self):
        tid = self.card(artifacts=[self.write('profile/reports/x.md', REPORT)])
        self.comment(tid, 'RAPPORT COMPLET (copie de ~/y.md)\n\nVersion du commentaire ' + 'x' * 400)
        r = self.report(tid)
        self.assertEqual(r['from'], 'commentaire')
        self.assertTrue(r['content'].startswith('Version du commentaire'))

    def test_summary_only_when_nothing_else(self):
        tid = self.card(artifacts=['/nulle/part/absent.md'])
        r = self.report(tid)
        self.assertEqual((r['state'], r['content']), ('summary', SUMMARY))

    def test_no_comment_table_does_not_break_reading(self):
        c = sqlite3.connect(self.db)
        c.execute('drop table task_comments'); c.commit(); c.close()
        tid = self.card(artifacts=[self.write('profile/reports/x.md', REPORT)])
        self.assertEqual(self.report(tid)['from'], 'fichier')

    def test_secrets_are_redacted_in_reading(self):
        tid = self.card(artifacts=[self.write('profile/reports/s.md', '# R\nclé sk-abcdefghijklmnopqrstuvwxyz0123456789 ici\n' + 'x' * 400)])
        self.assertNotIn('sk-abcdefghijklmnopqrstuvwxyz', self.report(tid)['content'])


class Picking(Base):
    def test_reports_dir_md_first_then_txt_then_first_md(self):
        a = self.write('profile/documents/a.md', 'autre md ' * 50)
        b = self.write('profile/reports/b.txt', 'texte reports ' * 50)
        c = self.write('profile/reports/c.md', 'md reports ' * 50)
        self.assertEqual(report_net.pick_report([a, b, c], self.home)[1], 'md reports ' * 50 and ('md reports ' * 50).strip())
        self.assertEqual(report_net.pick_report([a, b], self.home)[1], ('texte reports ' * 50).strip())
        a2 = self.write('profile/documents/a2.md', 'second md ' * 50)
        self.assertEqual(report_net.pick_report([self.write('profile/documents/z.csv', 'x'), a, a2], self.home)[1], ('autre md ' * 50).strip())

    def test_paths_cited_in_summary_are_used_when_no_artifacts(self):
        md = self.write('profile/reports/cite.md', REPORT)
        tid = self.card(summary='Rapport : %s' % report_net.short_path(md, self.home))
        d = report_net.ensure(self.db, 'default', tid, lambda *a: None, home=self.home)
        self.assertEqual(d['action'], 'copy')

    def test_unsafe_or_missing_files_are_refused(self):
        outside = Path(self.tmp.name) / 'dehors.md'
        outside.write_text(REPORT)
        secret = self.write('.ssh/notes.md', REPORT)
        self.assertIsNone(report_net.pick_report([str(outside), secret, str(self.home / 'absent.md')], self.home))

    def test_comment_is_bounded_and_redacted(self):
        big = '# R\nsk-abcdefghijklmnopqrstuvwxyz0123456789\n' + 'ligne\n' * 20000
        text = report_net.comment_text('~/r.md', big)
        self.assertLessEqual(len(text), report_net.COMMENT_MAX + 400)
        self.assertNotIn('sk-abcdefghijklmnopqrstuvwxyz', text)
        self.assertIn('tronqué', text)

    def test_file_not_longer_than_result_is_skipped(self):
        tid = self.card(result='x' * 100, artifacts=[self.write('profile/reports/p.md', 'court')])
        self.assertEqual(report_net.ensure(self.db, 'gona', tid, lambda *a: self.fail('non'), home=self.home)['action'], 'skip')

    def test_card_not_done_is_untouched(self):
        tid = self.card(status='running', artifacts=[self.write('profile/reports/p.md', REPORT)])
        self.assertEqual(report_net.ensure(self.db, 'gona', tid, lambda *a: self.fail('non'), home=self.home)['why'], 'pas terminée')


class Catchup(Base):
    def test_catchup_adds_only_missing_reports_and_lists_unrecoverable(self):
        ok = self.card('t_00000001', artifacts=[self.write('profile/reports/a.md', REPORT)])
        self.card('t_00000002', artifacts=['/disparu/rapport.md'])
        self.card('t_00000003')
        self.card('t_00000004', result='R' * 500, artifacts=[self.write('profile/reports/d.md', REPORT)])
        calls = []
        rows = report_net.catchup([('gona', self.db)], lambda b, t, x: calls.append(t), home=self.home)
        by = {r['id']: r for r in rows}
        self.assertEqual(calls, ['t_00000001'])
        self.assertEqual(by['t_00000001']['action'], 'written')
        self.assertEqual(by['t_00000002']['why'], 'fichier introuvable ou illisible')
        self.assertEqual(by['t_00000003']['why'], 'aucun artifact texte')
        self.assertEqual(by['t_00000004']['why'], 'result déjà complet')
        # le résultat d'une carte n'est jamais modifié
        self.assertEqual(self.k.execute("select result from tasks where id='t_00000004'").fetchone()[0], 'R' * 500)

    def test_dry_run_writes_nothing(self):
        self.card('t_00000001', artifacts=[self.write('profile/reports/a.md', REPORT)])
        rows = report_net.catchup([('gona', self.db)], None, home=self.home)
        self.assertEqual(rows[0]['action'], 'copy')


class WriterAndHook(Base):
    def test_writer_builds_cli_comment_without_task_env(self):
        seen = {}
        class R:
            returncode = 0; stdout = ''; stderr = ''
        def runner(cmd, **kw):
            seen.update(cmd=cmd, env=kw['env']); return R()
        import os
        os.environ['HERMES_KANBAN_TASK'] = 't_zzz'; os.environ['HERMES_KANBAN_DB'] = '/tmp/autre.db'
        try:
            report_net.Writer('/bin/hermes', 'gpt5', runner)('gona', 't_1', 'RAPPORT COMPLET (copie de x)\n\ncorps')
        finally:
            del os.environ['HERMES_KANBAN_TASK']; del os.environ['HERMES_KANBAN_DB']
        cmd = seen['cmd']
        self.assertEqual(cmd[:6], ['/bin/hermes', '-p', 'gpt5', 'kanban', '--board', 'gona'])
        self.assertIn('comment', cmd); self.assertIn('t_1', cmd)
        self.assertNotIn('HERMES_KANBAN_TASK', seen['env'])
        self.assertNotIn('HERMES_KANBAN_DB', seen['env'])   # sinon le board `default` écrirait dans la base du worker

    def test_writer_error_is_reported(self):
        class R:
            returncode = 2; stdout = ''; stderr = 'boom'
        with self.assertRaises(RuntimeError):
            report_net.Writer('/bin/hermes', 'gpt5', lambda *a, **k: R())('gona', 't_1', 'x')

    def test_feed_poll_runs_the_safety_net_on_completion(self):
        chat = Path(self.tmp.name) / 'chat.db'
        be = backend_api.ApiBackend(chat, type('S', (), {'start_run': lambda *a, **k: 'r', 'events': lambda *a: iter(()),
                                                           'status': lambda *a: {'status': 'completed', 'output': ''}})(), 'gpt5')
        f = feed.Feed(be, lambda: [('gona', self.db)], None, None, None)
        calls = []
        f.report_writer = lambda b, t, x: calls.append((b, t))
        f.poll_once()   # première vue : curseur seulement
        md = self.write('profile/reports/n.md', REPORT)
        # Feed lit le home réel : on fournit un chemin absolu sous un faux home via monkeypatch de Path.home
        real = Path.home
        Path.home = classmethod(lambda cls: self.home)
        try:
            self.card('t_00000009', artifacts=[md])
            f.poll_once()
        finally:
            Path.home = real
        self.assertEqual(calls, [('gona', 't_00000009')])

    def test_task_brief_demands_plain_result_and_media(self):
        src = (Path(tasks.__file__)).read_text(encoding='utf-8')
        self.assertIn('kanban_complete(result=', src)
        self.assertIn('## En clair', src)          # règle 24/12/2026 : résultat en français simple, en tête
        self.assertNotIn('## Question', src)       # règle À toi (24/12/2026) : aucune question dans le compte rendu
        self.assertIn('RÈGLE À TOI', src)          # la décision se crée dans « À toi » AVANT le blocage
        self.assertIn('demander --carte', src)     # avec l'appel atoi.py exact
        self.assertIn('Une question t’attend dans À toi', src)   # phrase neutre, sans question
        self.assertIn('MEDIA:', src)               # livrable visuel montré en tête (vidéo ou image)
        self.assertIn('## Détails', src)           # le technique reste, interne
        self.assertNotIn('RAPPORT COMPLET : Thibaud lit les cartes', src)   # plus de rapport technique à afficher


if __name__ == '__main__':
    unittest.main()
