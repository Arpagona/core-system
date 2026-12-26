"""Synchronisation du fil MC avec le DM Telegram privé : tout est simulé (faux moteur Hermes, faux Telegram, base jetable)."""
import asyncio, http.server, json, os, sys, tempfile, threading, time, unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_backend_api import FakeHermes  # noqa: E402  (pose aussi l'environnement de test)
import backend_api, telegram_sync  # noqa: E402

OWNER = '1000001'


class FakeTelegram(http.server.BaseHTTPRequestHandler):
    sent = []; mode = 'ok'; next_id = 100
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', '0'))) or b'{}')
        if FakeTelegram.mode == 'down':
            self.send_response(502); self.end_headers(); return
        if FakeTelegram.mode == '429':
            self.send_response(429); self.end_headers(); self.wfile.write(b'{"parameters":{"retry_after":1}}'); return
        FakeTelegram.next_id += 1
        FakeTelegram.sent.append({'chat_id': body['chat_id'], 'text': body['text'], 'id': FakeTelegram.next_id, 'path': self.path})
        out = json.dumps({'ok': True, 'result': {'message_id': FakeTelegram.next_id}}).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(out)))
        self.end_headers(); self.wfile.write(out)


class SyncBase(unittest.TestCase):
    def setUp(self):
        FakeHermes.runs = {}; FakeHermes.keys = {}; FakeHermes.started = 0; FakeHermes.fail = False; FakeHermes.slow = threading.Event()
        FakeTelegram.sent = []; FakeTelegram.mode = 'ok'
        self.fake = http.server.ThreadingHTTPServer(('127.0.0.1', 0), FakeHermes)
        self.tg = http.server.ThreadingHTTPServer(('127.0.0.1', 0), FakeTelegram)
        for s in (self.fake, self.tg): threading.Thread(target=s.serve_forever, daemon=True).start()
        self.tmp = tempfile.TemporaryDirectory(); d = Path(self.tmp.name)
        self.db = d / 'chat.db'; self.cfg = d / 'telegram_sync.json'; self.env = d / '.env'
        self.env.write_text('TELEGRAM_BOT_TOKEN=123:TEST-ONLY\n')
        self.boot()
        self.enable()
    def boot(self):
        self.be = backend_api.ApiBackend(self.db, backend_api.HermesClient('http://127.0.0.1:%d' % self.fake.server_port), 'gpt5')
        self.sync = telegram_sync.TelegramSync(self.be, self.cfg, self.env, 'http://127.0.0.1:%d' % self.tg.server_port)
        self.be.mirror = self.sync.mirror
    def enable(self, **extra):
        self.cfg.write_text(json.dumps(dict({'enabled': True, 'chat_id': OWNER, 'enabled_at': time.time() - 1}, **extra)))
    def tearDown(self):
        self.fake.shutdown(); self.tg.shutdown(); self.fake.server_close(); self.tg.server_close(); self.tmp.cleanup()
    def msg(self, text, mid, **kw):
        return dict({'chat_id': OWNER, 'user_id': OWNER, 'chat_type': 'dm', 'message_id': str(mid), 'text': text}, **kw)
    def wait(self, cond, t=8):
        end = time.time() + t
        while time.time() < end:
            if cond(): return
            time.sleep(0.05)
        self.fail('condition non atteinte')
    def done(self, sub):
        return lambda: self.be.reply(self.be.active_id(), sub)['state'] == 'ready'
    def texts(self): return [m['text'] for m in FakeTelegram.sent]


class InboundTests(SyncBase):
    def test_disabled_is_passthrough_and_writes_nothing(self):
        self.cfg.write_text(json.dumps({'enabled': False, 'chat_id': OWNER}))
        self.assertEqual(self.sync.inbound(self.msg('salut', 1))['action'], 'passthrough')
        self.cfg.unlink()
        self.assertEqual(self.sync.inbound(self.msg('salut', 2))['reason'], 'disabled')
        self.assertEqual(FakeHermes.started, 0); self.assertEqual(self.be.messages(self.be.active_id())['messages'], [])

    def test_other_recipients_are_never_intercepted(self):
        for bad in (self.msg('x', 1, chat_id='2000002', user_id='2000002'),            # autre personne
                    self.msg('x', 2, chat_id='-100123', user_id=OWNER, chat_type='group'),  # groupe
                    self.msg('x', 3, user_id='2000002'),                                  # autre auteur dans le chat
                    self.msg('x', 4, chat_type='supergroup')):
            self.assertEqual(self.sync.inbound(bad)['action'], 'passthrough')
        self.assertEqual(FakeHermes.started, 0)

    def test_telegram_message_enters_the_same_thread_and_answer_returns(self):
        r = self.sync.inbound(self.msg('combien font 2+2 ?', 11))
        self.assertEqual(r, {'action': 'handled', 'submission': 'tg-%s-11' % OWNER})
        self.wait(self.done('tg-%s-11' % OWNER))
        msgs = self.be.messages(self.be.active_id())['messages']
        self.assertEqual([m['role'] for m in msgs], ['user', 'assistant'])
        self.assertEqual(msgs[0]['origin'], 'telegram')           # marqué dans MC
        self.sync.pump_once()
        self.assertEqual(self.texts(), ['Bonjour combien font 2+2 ?'])  # réponse revenue dans le DM, pas d'écho du message

    def test_mc_then_telegram_followup_share_context_and_mirror_both_ways(self):
        sid = self.be.active_id()
        self.be.send(sid, 'ouvre le dossier Dupont', 'imac-mc-aaaaaaaa'); self.wait(self.done('imac-mc-aaaaaaaa'))
        self.sync.inbound(self.msg('et le devis ?', 12)); self.wait(self.done('tg-%s-12' % OWNER))
        self.be.send(sid, 'merci', 'imac-mc-bbbbbbbb'); self.wait(self.done('imac-mc-bbbbbbbb'))
        sessions = {r['session'] for r in FakeHermes.runs.values()}
        self.assertEqual(len(sessions), 1, 'MC et Telegram doivent parler à la MÊME session Hermes')
        self.assertEqual(FakeHermes.started, 3)                  # une inférence par message, pas de second agent
        while self.sync.pump_once(): pass
        self.assertEqual(self.texts(), ['🖥️ Depuis Mission Control : ouvre le dossier Dupont', 'Bonjour ouvre le dossier Dupont',
                                        'Bonjour et le devis ?', '🖥️ Depuis Mission Control : merci', 'Bonjour merci'])
        self.assertTrue(all(m['chat_id'] == OWNER for m in FakeTelegram.sent))

    def test_telegram_then_mc_followup(self):
        self.sync.inbound(self.msg('note ceci', 13)); self.wait(self.done('tg-%s-13' % OWNER))
        self.be.send(self.be.active_id(), 'et la suite ?', 'imac-mc-cccccccc'); self.wait(self.done('imac-mc-cccccccc'))
        self.assertEqual(len({r['session'] for r in FakeHermes.runs.values()}), 1)
        self.assertEqual([m['role'] for m in self.be.messages(self.be.active_id())['messages']], ['user', 'assistant', 'user', 'assistant'])

    def test_replay_and_reconnection_never_infer_twice(self):
        self.sync.inbound(self.msg('une seule fois', 14)); self.wait(self.done('tg-%s-14' % OWNER))
        self.assertTrue(self.sync.inbound(self.msg('une seule fois', 14))['duplicate'])      # rejeu passerelle
        self.boot(); self.wait(lambda: True)                                                   # redémarrage de MC
        self.assertTrue(self.sync.inbound(self.msg('une seule fois', 14))['duplicate'])      # rejeu après reconnexion
        while self.sync.pump_once(): pass
        self.sync.pump_once(); self.sync.pump_once()
        self.assertEqual(FakeHermes.started, 1)
        self.assertEqual(self.texts(), ['Bonjour une seule fois'])                            # un seul message sortant
        self.assertEqual(len(self.be.messages(self.be.active_id())['messages']), 2)

    def test_reply_quote_is_given_to_the_agent(self):
        self.sync.inbound(self.msg('oui', 15, reply_to_text='Je lance le test ?')); self.wait(self.done('tg-%s-15' % OWNER))
        self.assertIn('[Replying to: "Je lance le test ?"]', FakeHermes.runs['run_1']['input'])

    def test_media_and_native_commands_are_left_to_the_gateway(self):
        self.assertEqual(self.sync.inbound(self.msg('', 16))['reason'], 'not-text')
        self.assertEqual(self.sync.inbound(self.msg('/restart', 17))['reason'], 'native-command')
        self.assertEqual(self.sync.inbound(self.msg('/approve', 18))['action'], 'passthrough')
        self.assertEqual(FakeHermes.started, 0)

    def test_mc_commands_from_telegram(self):
        r = self.sync.inbound(self.msg('/status@mon_bot', 19)); self.assertEqual(r['command'], 'status')
        before = self.be.active_id()
        self.sync.inbound(self.msg('/new', 20)); self.assertNotEqual(self.be.active_id(), before)
        self.sync.inbound(self.msg('/new', 20))                                                # rejeu : pas de 2e conversation
        after = self.be.active_id(); self.assertEqual(len(self.be.channels()), 1)
        self.sync.inbound(self.msg('/stop', 21))
        while self.sync.pump_once(): pass
        self.assertEqual(len(self.texts()), 3); self.assertIn('Conversation', self.texts()[0]); self.assertEqual(self.texts()[1], 'Nouvelle conversation ouverte.')
        self.assertEqual(self.be.active_id(), after)


class OutboundTests(SyncBase):
    def test_nothing_before_activation_and_no_history_backfill(self):
        sid = self.be.active_id()
        self.cfg.write_text(json.dumps({'enabled': False}))
        self.be.send(sid, 'avant', 'imac-mc-dddddddd'); self.wait(self.done('imac-mc-dddddddd'))
        self.enable(enabled_at=time.time())          # activation maintenant : le passé n'est pas rejoué
        self.assertEqual(self.sync.pump_once(), 0); self.assertEqual(FakeTelegram.sent, [])

    def test_telegram_outage_never_blocks_mc_and_recovers_in_order(self):
        FakeTelegram.mode = 'down'
        sid = self.be.active_id(); t0 = time.time()
        self.be.send(sid, 'pendant la panne', 'imac-mc-eeeeeeee'); self.wait(self.done('imac-mc-eeeeeeee'))
        self.assertLess(time.time() - t0, 5)                         # MC répond normalement
        self.assertEqual(self.be.messages(sid)['messages'][-1]['text'], 'Bonjour pendant la panne')
        self.assertEqual(self.sync.pump_once(), 0)
        self.assertEqual(self.sync.status()['outbox'], {'pending': 2}); self.assertEqual(self.sync.last_error, 'HTTP 502')
        FakeTelegram.mode = 'ok'
        with self.be._db() as c: c.execute('update tg_outbox set next_at=0')
        self.assertEqual(self.sync.pump_once(), 2)
        self.assertEqual(self.texts(), ['🖥️ Depuis Mission Control : pendant la panne', 'Bonjour pendant la panne'])

    def test_rate_limit_waits_instead_of_hammering(self):
        self.be.mirror('assistant', 'a', 'k1'); FakeTelegram.mode = '429'
        self.assertEqual(self.sync.pump_once(), 0); self.assertEqual(self.sync.pump_once(), 0)
        with self.be._db() as c: self.assertEqual(c.execute('select attempts from tg_outbox').fetchone()[0], 0)   # attente, pas d'essai en plus

    def test_long_outage_collapses_into_one_resume_message(self):
        self.enable(enabled_at=time.time() - 5000)
        for i in range(9): self.be.mirror('notice', 'événement %d' % i, 'n:%d' % i)
        self.be.mirror('assistant', 'Réponse finale', 'a:z')
        with self.be._db() as c: c.execute('update tg_outbox set created=created-1000')
        self.assertEqual(self.sync.pump_once(), 1)
        self.assertEqual(len(FakeTelegram.sent), 1); self.assertIn('10 messages', FakeTelegram.sent[0]['text']); self.assertIn('Réponse finale', FakeTelegram.sent[0]['text'])
        self.assertEqual(self.sync.pump_once(), 0); self.assertEqual(len(FakeTelegram.sent), 1)

    def test_old_messages_expire(self):
        self.be.mirror('assistant', 'trop vieux', 'a:old')
        with self.be._db() as c: c.execute('update tg_outbox set created=created-%d' % (telegram_sync.EXPIRE_S + 10))
        self.sync.pump_once(); self.assertEqual(FakeTelegram.sent, []); self.assertEqual(self.sync.status()['outbox'], {'expired': 1})

    def test_long_text_is_split_and_media_tag_is_neutralised(self):
        self.be.mirror('assistant', ('mot ' * 1500) + '\nMEDIA:/tmp/x.png', 'a:long')
        self.sync.pump_once()
        self.assertGreaterEqual(len(FakeTelegram.sent), 2); self.assertTrue(all(len(m['text']) <= 4096 for m in FakeTelegram.sent))
        self.assertNotIn('MEDIA:', ''.join(self.texts())); self.assertIn('fichier joint', ''.join(self.texts()))

    def test_background_task_result_visible_on_both_sides_and_reply_routes_to_card(self):
        posted = self.be.commit_feed([{'source': 'kanban:t_1:blocked', 'text': '**Tâche t_1** attend ta décision',
                                       'ref': {'type': 'kanban', 'task': 't_1', 'board': 'gona', 'title': 'Test', 'state': 'waiting'}}], {})
        self.assertEqual(posted, 1)
        self.assertTrue(any(m['role'] == 'notice' for m in self.be.messages(self.be.active_id())['messages']))   # côté MC
        self.sync.pump_once(); self.assertEqual(self.texts(), ['Tâche t_1 attend ta décision'])                    # côté Telegram
        calls = []
        class Board:
            def reply(s, task, text): calls.append((task, text)); return {'note': 'Réponse transmise à t_1', 'resumed': True}
        self.be.tasks = Board()
        r = self.sync.inbound(self.msg('oui vas-y', 30, reply_to_message_id=str(FakeTelegram.sent[0]['id'])))
        self.assertEqual(r, {'action': 'handled', 'task': 't_1'}); self.assertEqual(calls, [('t_1', 'oui vas-y')])
        self.assertEqual(FakeHermes.started, 0)                      # pas d'inférence : la réponse va à la carte
        self.assertTrue(self.sync.inbound(self.msg('oui vas-y', 30, reply_to_message_id=str(FakeTelegram.sent[0]['id'])))['duplicate'])
        self.assertEqual(len(calls), 1)
        self.sync.pump_once(); self.assertEqual(self.texts()[-1], 'Réponse transmise à t_1')
        # le fil de MC garde la réponse, marquée Telegram
        self.assertEqual([m.get('origin') for m in self.be.messages(self.be.active_id())['messages'] if m['role'] == 'user'], ['telegram'])

    def test_bot_token_never_in_outbox_or_status(self):
        self.be.mirror('assistant', 'x', 'a:s'); self.sync.pump_once()
        self.assertNotIn('TEST-ONLY', json.dumps(self.sync.status())); self.assertIn('/botTEST'.replace('TEST', '123:TEST-ONLY'), FakeTelegram.sent[0]['path'])
        with self.be._db() as c: self.assertNotIn('TEST-ONLY', json.dumps([list(r) for r in c.execute('select * from tg_outbox')]))

    def test_user_echo_can_be_switched_off(self):
        self.enable(mirror_mc_user=False)
        sid = self.be.active_id(); self.be.send(sid, 'discret', 'imac-mc-ffffffff'); self.wait(self.done('imac-mc-ffffffff'))
        while self.sync.pump_once(): pass
        self.assertEqual(self.texts(), ['Bonjour discret'])


class PluginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location('mc_tg_plugin', Path(__file__).resolve().parents[1] / 'plugin/mc-telegram-sync/__init__.py')
        cls.mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(cls.mod)

    def ev(self, **kw):
        src = SimpleNamespace(platform=SimpleNamespace(value='telegram'), chat_type='dm', user_id=OWNER, chat_id=OWNER, thread_id=None, is_bot=False)
        base = dict(source=src, internal=False, message_type=SimpleNamespace(value='text'), media_urls=[], media_types=[], text='salut',
                    message_id='7', reply_to_message_id=None, reply_to_text=None)
        base.update(kw); return SimpleNamespace(**base)

    def test_eligibility(self):
        e = self.mod.eligible
        self.assertTrue(e(self.ev()))
        self.assertTrue(e(self.ev(message_type=SimpleNamespace(value='command'), text='/status')))
        for bad in (self.ev(media_urls=['/tmp/a.jpg']), self.ev(message_type=SimpleNamespace(value='voice')), self.ev(text='  '), self.ev(internal=True)):
            self.assertFalse(e(bad))
        for k, v in (('chat_type', 'group'), ('thread_id', '5'), ('chat_id', '-100'), ('is_bot', True), ('user_id', '9')):
            ev = self.ev(); setattr(ev.source, k, v); self.assertFalse(e(ev), k)
        ev = self.ev(); ev.source.platform = SimpleNamespace(value='discord'); self.assertFalse(e(ev))

    def run_hook(self, answer, ev=None, gw=None):
        calls = []
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(s, *a): pass
            def do_POST(s):
                body = json.loads(s.rfile.read(int(s.headers['Content-Length'])))
                calls.append((s.path, s.headers.get('X-MC-Token'), s.headers.get('X-Gona'), body))
                if answer == 'error': s.send_response(500); s.end_headers(); return
                out = json.dumps(answer).encode(); s.send_response(200); s.send_header('Content-Length', str(len(out))); s.end_headers(); s.wfile.write(out)
        srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
        home = Path(tempfile.mkdtemp()); (home / 'gona-mission-control').mkdir(); (home / 'gona-mission-control/token').write_text('tok-test')
        gw = gw or SimpleNamespace(_resolve_profile_home_for_source=lambda src: home)
        try:
            with unittest.mock.patch.dict(os.environ, {'GONA_MC_URL': 'http://127.0.0.1:%d' % srv.server_port}):
                hook = self.mod.make_hook(home)
                return asyncio.run(hook(event=ev or self.ev(), gateway=gw)), calls
        finally:
            srv.shutdown(); srv.server_close()

    def test_handled_becomes_skip_and_payload_is_minimal(self):
        res, calls = self.run_hook({'action': 'handled'})
        self.assertEqual(res, {'action': 'skip', 'reason': 'mc-sync'})
        path, tok, gona, body = calls[0]
        self.assertEqual((path, tok, gona), ('/api/telegram/inbound', 'tok-test', '1'))
        self.assertEqual(body['text'], 'salut'); self.assertEqual(body['chat_id'], OWNER)

    def test_passthrough_lets_the_gateway_work(self):
        self.assertIsNone(self.run_hook({'action': 'passthrough', 'reason': 'disabled'})[0])

    def test_mc_error_or_down_falls_back_to_gateway_without_loss(self):
        res, calls = self.run_hook('error'); self.assertIsNone(res); self.assertEqual(len(calls), 2)   # 2 essais, même identifiant
        home = Path(tempfile.mkdtemp()); (home / 'gona-mission-control').mkdir(); (home / 'gona-mission-control/token').write_text('t')
        with unittest.mock.patch.dict(os.environ, {'GONA_MC_URL': 'http://127.0.0.1:9'}):
            self.assertIsNone(asyncio.run(self.mod.make_hook(home)(event=self.ev(), gateway=SimpleNamespace(_resolve_profile_home_for_source=lambda s: home))))

    def test_other_profiles_bots_are_never_intercepted(self):
        other = SimpleNamespace(_resolve_profile_home_for_source=lambda src: Path('/tmp/profil-autre'))
        res, calls = self.run_hook({'action': 'handled'}, gw=other); self.assertIsNone(res); self.assertEqual(calls, [])
        def boom(src): raise RuntimeError('x')
        res, calls = self.run_hook({'action': 'handled'}, gw=SimpleNamespace(_resolve_profile_home_for_source=boom)); self.assertIsNone(res); self.assertEqual(calls, [])
        res, calls = self.run_hook({'action': 'handled'}, gw=SimpleNamespace()); self.assertIsNone(res); self.assertEqual(calls, [])   # échec = refus

    def test_ineligible_never_calls_mc(self):
        ev = self.ev(media_urls=['/tmp/a.jpg']); res, calls = self.run_hook({'action': 'handled'}, ev)
        self.assertIsNone(res); self.assertEqual(calls, [])


class PluginInstallCheck(unittest.TestCase):
    """Régression : le plugin placé seulement dans le dossier par défaut n'était pas chargé pour le profil servi."""
    def test_missing_plugin_and_config_reported(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(len(telegram_sync.plugin_problems(d)), 2)
            (Path(d) / 'plugins/mc-telegram-sync').mkdir(parents=True)
            (Path(d) / 'plugins/mc-telegram-sync/__init__.py').write_text('')
            (Path(d) / 'config.yaml').write_text('plugins:\n  enabled:\n    - disk-cleanup\n    - mc-telegram-sync\n')
            self.assertEqual(telegram_sync.plugin_problems(d), [])


import unittest.mock  # noqa: E402

if __name__ == '__main__':
    unittest.main()
