"""Objectif persistant (/goal natif Hermes) : client, passerelle, refus, boucle et Stop.
Le banc est isolé : faux moteur Hermes local + faux client d'objectif (aucun appel au vrai gateway)."""
import http.server
import json
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name); os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import backend_api, goal_rpc, goal_client, server  # noqa: E402
from unittest.mock import patch  # noqa: E402


class FakeHermes(http.server.BaseHTTPRequestHandler):
    runs = {}; keys = {}; started = 0; slow = threading.Event(); on_run = None
    def log_message(self, *a): pass
    def _json(self, obj, code=200):
        b = json.dumps(obj).encode(); self.send_response(code); self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        n = int(self.headers.get('Content-Length', '0')); body = json.loads(self.rfile.read(n) or b'{}')
        if self.path == '/v1/runs':
            key = self.headers.get('Idempotency-Key')
            if key in FakeHermes.keys: return self._json({'run_id': FakeHermes.keys[key]})
            FakeHermes.started += 1; rid = 'run_%d' % FakeHermes.started
            FakeHermes.keys[key] = rid; FakeHermes.runs[rid] = {'input': body['input'], 'session': body['session_id'], 'status': 'running'}
            if FakeHermes.on_run: FakeHermes.on_run(body['session_id'])   # le premier tour crée la session Hermes
            return self._json({'run_id': rid})
        if self.path.endswith('/steer'):
            FakeHermes.runs[self.path.split('/')[3]].setdefault('steers', []).append(body['input']); return self._json({'accepted': True})
        if self.path.endswith('/stop'):
            FakeHermes.runs[self.path.split('/')[3]]['status'] = 'cancelled'; FakeHermes.slow.set(); return self._json({'status': 'stopping'})
        self._json({}, 404)
    def do_GET(self):
        rid = self.path.split('/')[3]; run = FakeHermes.runs[rid]
        if self.path.endswith('/events'):
            self.send_response(200); self.send_header('Content-Type', 'text/event-stream'); self.end_headers()
            def ev(o): self.wfile.write(('data: ' + json.dumps(o) + '\n\n').encode()); self.wfile.flush()
            if run['input'].startswith('lent'):
                FakeHermes.slow.wait(5); return
            ev({'event': 'message.delta', 'delta': 'Réponse à : ' + run['input']})
            run['status'] = 'completed'; run['output'] = 'Réponse à : ' + run['input']
            return
        self._json({'status': run['status'], 'output': run.get('output', '')})


def state(goal, status='active', turns=0, max_turns=12, reason=''):
    return {'goal': goal, 'status': status, 'turns_used': turns, 'max_turns': max_turns, 'paused_reason': reason,
            'verdict': '', 'reason': '', 'subgoals': []}


class FakeGoal:
    """Même contrat que goal_client.GoalClient, en mémoire."""
    def __init__(self):
        self.calls = []; self.states = {}; self.next = []; self.cmd = None; self.evaluating = threading.Event()
        self.unknown = set()   # sessions Hermes pas encore ouvertes (aucun tour joué) -> invalid_request: not_found
    def command(self, session, arg, last_user=''):
        self.calls.append(('command', session, arg, last_user))
        if session in self.unknown: return {'ok': False, 'error': 'invalid_request: not_found'}
        if self.cmd: return self.cmd(arg)
        if arg in ('', 'status', 'show'):
            st = self.states.get(session)
            return {'ok': True, 'state': st, 'output': 'No active goal.' if not st else 'Goal: ' + st['goal'], 'prompt': None, 'kickoff': False, 'error': False}
        if arg == 'pause':
            st = self.states[session]; st['status'] = 'paused'; st['paused_reason'] = 'paused by user'
            return {'ok': True, 'state': dict(st), 'output': 'Goal paused.', 'prompt': None, 'kickoff': False, 'error': False}
        if arg == 'resume':
            st = self.states[session]; st['status'] = 'active'; st['paused_reason'] = ''
            return {'ok': True, 'state': dict(st), 'output': 'Goal resumed.', 'prompt': st['goal'], 'kickoff': False, 'error': False}
        if arg == 'clear':
            self.states.pop(session, None)
            return {'ok': True, 'state': None, 'output': 'Goal cleared.', 'prompt': None, 'kickoff': False, 'error': False}
        if arg.startswith('gate ') or arg.startswith('wait'):
            return {'ok': True, 'state': None, 'output': 'SHOULD NOT HAPPEN', 'prompt': None, 'kickoff': False, 'error': True}
        st = state(arg); self.states[session] = st
        return {'ok': True, 'state': dict(st), 'output': '🎯 Goal set: ' + arg, 'prompt': arg, 'kickoff': True, 'error': False}
    def state(self, session):
        self.calls.append(('state', session))
        return {'ok': True, 'state': self.states.get(session)}
    def evaluate(self, session, text):
        self.calls.append(('evaluate', session, text))
        st = self.states.get(session)
        if not st or st['status'] != 'active':
            return {'ok': True, 'decision': {'status': 'inactive', 'should_continue': False, 'verdict': 'inactive'}, 'state': st}
        self.evaluating.set()
        if self.next: return self.next.pop(0)(st)
        st['turns_used'] += 1; st['status'] = 'done'
        return {'ok': True, 'decision': {'status': 'done', 'should_continue': False, 'verdict': 'done', 'reason': 'objectif rempli', 'message': '✓ Goal achieved'},
                'state': dict(st)}


class GoalBackendTests(unittest.TestCase):
    def setUp(self):
        FakeHermes.runs = {}; FakeHermes.keys = {}; FakeHermes.started = 0; FakeHermes.slow = threading.Event(); FakeHermes.on_run = None
        self.fake = http.server.ThreadingHTTPServer(('127.0.0.1', 0), FakeHermes)
        threading.Thread(target=self.fake.serve_forever, daemon=True).start()
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / 'chat.db'
        self.be = backend_api.ApiBackend(self.db, backend_api.HermesClient('http://127.0.0.1:%d' % self.fake.server_port), 'gpt5')
        self.goal = FakeGoal(); self.be.goal = self.goal
    def tearDown(self):
        end = time.time() + 4
        while time.time() < end and any((v or {}).get('running') for v in list(self.be._live.values())):
            time.sleep(.05)
        time.sleep(.4)   # laisse le worker finir écriture et juge avant de supprimer la base jetable
        self.fake.shutdown(); self.fake.server_close(); self.tmp.cleanup()
    def texts(self, sid):
        return [(m['role'], m['text']) for m in self.be.messages(sid)['messages']]
    def wait_for(self, fn, t=8):
        end = time.time() + t
        while time.time() < end:
            if fn(): return True
            time.sleep(0.03)
        return False
    def wait_runs(self, n, t=8):
        self.assertTrue(self.wait_for(lambda: FakeHermes.started >= n and not (self.be._live.get(self.be.active_id()) or {}).get('running'), t),
                        'tour %d non terminé : %s' % (n, self.texts(self.be.active_id())))

    def test_menu_lists_goal_with_plain_french_description(self):
        entry = [c for c in server.COMMANDS if c['command'] == '/goal']
        self.assertEqual(len(entry), 1)
        self.assertTrue(entry[0]['arg'])
        self.assertIn('objectif', entry[0]['description'].lower())

    def test_valid_command_accepts_goal_text_and_keeps_other_commands_strict(self):
        for ok in ('/goal', '/goal pause', '/goal Préparer le devis — "Dupont" (urgent, 1 200 €)', '/goal -- gate ouvre la porte', '/goal ' + 'a' * 1000):
            self.assertTrue(server.valid_command(ok), ok[:40])
        for bad in ('/goal ' + 'a' * 1001, '/goal\nfais mal', '/goal\x00x', '/bonjour; rm -rf /', '', 'bonjour'):
            self.assertFalse(server.valid_command(bad), bad[:40])
        self.assertTrue(server.valid_command('/stop'))
        self.assertTrue(server.valid_command('/seuil 15'))

    def test_goal_rpc_validates_input_and_parses_state(self):
        st = goal_rpc.parse_state(json.dumps({'goal': 'Tondre', 'status': 'active', 'turns_used': 1, 'max_turns': 12, 'subgoals': ['a', 'b']}))
        self.assertEqual((st['goal'], st['status'], st['turns_used'], st['max_turns'], st['subgoals']), ('Tondre', 'active', 1, 12, ['a', 'b']))
        self.assertIsNone(goal_rpc.parse_state(None)); self.assertIsNone(goal_rpc.parse_state('pas du json'))
        for bad in ({'op': 'x', 'id': 'mc-1'}, {'op': 'state', 'id': 'mc 1'}, {'op': 'state', 'id': 'mc-1', 'arg': 'x'},
                    {'op': 'command', 'id': 'mc-1', 'arg': 'a' * 1201}, {'op': 'state', 'id': 3}):
            with self.assertRaises(ValueError): goal_rpc.validate(bad)
        self.assertEqual(goal_rpc.validate({'op': 'evaluate', 'id': 'mc-1', 'text': 'ok'}), 'evaluate')

    def test_goal_client_reads_reply_and_reports_failures(self):
        tmp = Path(self.tmp.name)
        good = tmp / 'good.py'; good.write_text('import json,sys; json.load(sys.stdin); print(json.dumps({"ok": True, "state": {"goal": "x"}}))\n')
        empty = tmp / 'empty.py'; empty.write_text('print("pas de json")\n')
        slow = tmp / 'slow.py'; slow.write_text('import time; time.sleep(3)\n')
        self.assertEqual(goal_client.GoalClient('/tmp', '/tmp', sys.executable, good).state('mc-1')['state']['goal'], 'x')
        self.assertEqual(goal_client.GoalClient('/tmp', '/tmp', sys.executable, empty).state('mc-1')['error'], 'gateway_unavailable')
        self.assertEqual(goal_client.GoalClient('/tmp', '/tmp', sys.executable, slow, timeout=0.4).state('mc-1')['error'], 'timeout')
        self.assertEqual(goal_client.GoalClient('/tmp', '/tmp', '/nonexistent/python', good).state('mc-1')['error'], 'gateway_unavailable')

    def test_without_goal_client_command_is_honest(self):
        self.be.goal = None
        r = self.be.command(self.be.active_id(), '/goal faire')
        self.assertFalse(r['ok']); self.assertIn('indisponible', r['error'])

    def test_menu_shows_goal_only_when_it_can_work(self):
        self.assertIn('/goal', [c['command'] for c in server.menu_commands()])
        saved = self.be.goal
        try:
            with patch.object(server.config, 'BACKEND', 'api'), patch.object(server, 'API', self.be):
                self.assertIn('/goal', [c['command'] for c in server.menu_commands()])
                self.be.goal = None
                self.assertNotIn('/goal', [c['command'] for c in server.menu_commands()])
        finally:
            self.be.goal = saved

    def test_hermes_goal_ready_survives_unreadable_home(self):
        tmp = Path(self.tmp.name) / 'cache'
        tmp.mkdir(); (tmp / 'venv').mkdir(); (tmp / 'venv' / 'bin').mkdir()
        py = tmp / 'venv' / 'bin' / 'python'; py.write_text('')
        with patch.object(server, 'HERMES_PY', py):
            self.assertTrue(server.hermes_goal_ready())
        tmp.chmod(0o000)
        try:
            with patch.object(server, 'HERMES_PY', py):
                self.assertFalse(server.hermes_goal_ready())   # $HOME caché (ProtectHome) : pas de crash
        finally:
            tmp.chmod(0o755)

    def test_status_and_set_launch_kickoff_turn_then_judge(self):
        sid = self.be.active_id(); conv = self.be._conv(sid)
        idle = self.be.command(sid, '/goal')
        self.assertTrue(idle['ok']); self.assertEqual(idle['kind'], 'goal'); self.assertIsNone(idle['goal']); self.assertNotIn('started', idle)
        r = self.be.command(sid, '/goal Préparer le devis — "Dupont" (urgent)')
        self.assertTrue(r['ok']); self.assertTrue(r['started']); self.assertEqual(r['goal']['status'], 'active')
        self.assertEqual([c[1:3] for c in self.goal.calls if c[2]], [(conv['hermes_session'], 'Préparer le devis — "Dupont" (urgent)')])
        self.wait_runs(1)
        self.assertEqual(FakeHermes.runs['run_1']['input'], 'Préparer le devis — "Dupont" (urgent)')
        self.assertTrue(self.wait_for(lambda: any(t[0] == 'notice' and t[1].startswith('✓ Objectif atteint') for t in self.texts(sid))))
        msgs = self.texts(sid)
        self.assertEqual([m[0] for m in msgs], ['notice', 'assistant', 'notice'])
        self.assertTrue(msgs[0][1].startswith('🎯 Objectif : Préparer le devis'))
        self.assertIn('1 / 12', msgs[2][1])
        self.assertEqual(FakeHermes.started, 1)   # terminé : pas de relance

    def test_goal_continues_until_done_then_stops(self):
        sid = self.be.active_id()
        def cont(st):
            st['turns_used'] += 1
            return {'ok': True, 'decision': {'status': 'active', 'should_continue': True, 'continuation_prompt': 'Poursuis : ranger les factures',
                                             'verdict': 'continue', 'reason': 'factures restantes', 'message': ''}, 'state': dict(st)}
        self.goal.next = [cont]
        self.assertTrue(self.be.command(sid, '/goal ranger les factures')['ok'])
        self.wait_runs(2)
        self.assertEqual(FakeHermes.runs['run_2']['input'], 'Poursuis : ranger les factures')
        self.assertTrue(self.wait_for(lambda: any(t[0] == 'notice' and t[1].startswith('✓ Objectif atteint') for t in self.texts(sid))))
        msgs = self.texts(sid)
        self.assertIn(('notice', '↻ Objectif en cours (1 / 12 tours) : ranger les factures'), msgs)
        self.assertEqual(FakeHermes.started, 2)

    def test_goal_paused_by_user_cancels_pending_continuation(self):
        sid = self.be.active_id(); gate = threading.Event()
        def cont(st):
            st['turns_used'] += 1; gate.wait(5)
            return {'ok': True, 'decision': {'status': 'active', 'should_continue': True, 'continuation_prompt': 'encore', 'verdict': 'continue'}, 'state': dict(st)}
        self.goal.next = [cont]
        self.be.command(sid, '/goal faire le tri')
        self.assertTrue(self.goal.evaluating.wait(5))
        self.assertTrue(self.be.command(sid, '/goal pause')['ok'])
        gate.set(); time.sleep(.5)
        self.assertEqual(FakeHermes.started, 1)   # rien n'est relancé après la pause
        self.assertEqual(len([t for t in self.texts(sid) if t[0] == 'notice' and t[1].startswith('↻')]), 0)

    def test_stop_during_judge_cancels_continuation(self):
        sid = self.be.active_id(); gate = threading.Event()
        def cont(st):
            st['turns_used'] += 1; gate.wait(5)
            return {'ok': True, 'decision': {'status': 'active', 'should_continue': True, 'continuation_prompt': 'encore', 'verdict': 'continue'}, 'state': dict(st)}
        self.goal.next = [cont]
        self.be.command(sid, '/goal faire le tri')
        self.assertTrue(self.goal.evaluating.wait(5))
        self.assertTrue(self.be.command(sid, '/stop')['ok'])   # Stop pendant la vérification
        gate.set(); time.sleep(.5)
        self.assertEqual(FakeHermes.started, 1)

    def test_progress_pause_reason_is_shown(self):
        sid = self.be.active_id()
        def pause(st):
            st['turns_used'] += 1; st['status'] = 'paused'; st['paused_reason'] = 'gate failed: tests rouges'
            return {'ok': True, 'decision': {'status': 'paused', 'should_continue': False, 'verdict': 'needs_user', 'reason': 'une réponse de toi est nécessaire'}, 'state': dict(st)}
        self.goal.next = [pause]
        self.be.command(sid, '/goal faire le tri')
        self.wait_runs(1)
        self.assertTrue(self.wait_for(lambda: any(t[0] == 'notice' and 'Objectif en pause' in t[1] and '/goal resume' in t[1] for t in self.texts(sid))))
        self.assertEqual(FakeHermes.started, 1)

    def test_gate_wait_draft_are_refused_without_calling_gateway(self):
        sid = self.be.active_id()
        for text in ('/goal gate add ls', '/goal wait 5m', '/goal draft mon objectif', '/goal add critère', '/goal remove 1', '/goal subgoals'):
            r = self.be.command(sid, text)
            self.assertFalse(r['ok'], text); self.assertIn('non disponible', r['error'] + (r.get('text') or ''))
        self.assertEqual(self.goal.calls, [])
        self.assertEqual(FakeHermes.started, 0)

    def test_failures_are_readable(self):
        sid = self.be.active_id()
        self.goal.cmd = lambda arg: {'ok': False, 'error': 'gateway_unavailable'}
        self.assertIn('injoignable', self.be.command(sid, '/goal faire')['error'])
        self.goal.cmd = lambda arg: {'ok': False, 'error': 'timeout'}
        self.assertIn('répondu à temps', self.be.command(sid, '/goal faire')['error'])
        self.goal.cmd = lambda arg: {'ok': True, 'error': True, 'output': 'Usage: /goal add <criterion>'}
        r = self.be.command(sid, '/goal faire')
        self.assertFalse(r['ok']); self.assertEqual(r['error'], 'Usage: /goal add <criterion>')
        self.assertEqual(FakeHermes.started, 0)

    def test_judge_failure_is_notice_not_silent(self):
        sid = self.be.active_id()
        self.goal.next = [lambda st: {'ok': False, 'error': 'timeout'}]
        self.be.command(sid, '/goal faire le tri')
        self.wait_runs(1)
        self.assertTrue(self.wait_for(lambda: any(t[0] == 'notice' and 'vérification impossible' in t[1] for t in self.texts(sid))))

    def test_plain_turn_without_goal_never_calls_judge(self):
        sid = self.be.active_id()
        self.be.send(sid, 'bonjour', 'imac-mc-g0000001'); self.wait_for(lambda: any(r[0] == 'assistant' for r in self.texts(sid)))
        self.be.send(sid, 'encore', 'imac-mc-g0000002'); self.wait_for(lambda: len([r for r in self.texts(sid) if r[0] == 'assistant']) == 2)
        self.assertEqual([c[0] for c in self.goal.calls], ['state'])   # une seule lecture d'état, aucun juge

    def test_goal_in_virgin_conversation_sets_goal_after_first_turn(self):
        sid = self.be.active_id(); hs = self.be._conv(sid)['hermes_session']
        self.goal.unknown.add(hs)
        FakeHermes.on_run = lambda s: self.goal.unknown.discard(s)   # le premier tour ouvre la session Hermes
        r = self.be.command(sid, '/goal -- Préparer le devis Dupont')
        self.assertTrue(r['ok']); self.assertTrue(r['started']); self.assertEqual(r['goal']['status'], 'active')
        self.wait_runs(1)
        self.assertEqual(FakeHermes.runs['run_1']['input'], 'Préparer le devis Dupont')
        self.assertTrue(self.wait_for(lambda: any(t[0] == 'notice' and t[1].startswith('✓ Objectif atteint') for t in self.texts(sid))))
        msgs = self.texts(sid)
        self.assertEqual(msgs[0], ('notice', '🎯 Objectif : Préparer le devis Dupont'))   # budget pas encore connu
        self.assertIn('1 / 12', msgs[2][1])
        cmds = [c[2] for c in self.goal.calls if c[0] == 'command']
        self.assertEqual(cmds, ['-- Préparer le devis Dupont', 'Préparer le devis Dupont'])   # refus not_found puis pose réelle
        self.assertEqual(FakeHermes.started, 1)

    def test_status_pause_clear_on_virgin_conversation_are_honest(self):
        sid = self.be.active_id(); self.goal.unknown.add(self.be._conv(sid)['hermes_session'])
        for text in ('/goal', '/goal pause', '/goal clear'):
            r = self.be.command(sid, text)
            self.assertTrue(r['ok'], text); self.assertIsNone(r['goal']); self.assertNotIn('started', r)
        r = self.be.command(sid, '/goal resume')
        self.assertFalse(r['ok']); self.assertIn('Aucun objectif', r['error'])
        self.assertEqual(FakeHermes.started, 0)

    def test_stop_during_first_turn_of_virgin_goal_never_sets_it(self):
        sid = self.be.active_id(); self.goal.unknown.add(self.be._conv(sid)['hermes_session'])
        FakeHermes.on_run = lambda s: self.goal.unknown.discard(s)
        self.assertTrue(self.be.command(sid, '/goal lent objectif vierge')['started'])
        self.assertTrue(self.wait_for(lambda: FakeHermes.started == 1 and (self.be._live.get(sid) or {}).get('run_id')))
        self.assertTrue(self.be.command(sid, '/stop')['ok'])
        self.assertTrue(self.wait_for(lambda: not (self.be._live.get(sid) or {}).get('running')))
        time.sleep(.4)
        self.assertEqual([c[2] for c in self.goal.calls if c[0] == 'command'], ['lent objectif vierge'])   # jamais posé
        self.assertNotIn(sid, self.be._goal_state)
        self.assertFalse(any(t[0] == 'notice' and 'Objectif atteint' in t[1] for t in self.texts(sid)))

    def test_no_rotation_while_goal_is_active(self):
        with patch.dict(os.environ, {'MC_SESSION_IDLE_MINUTES': '240', 'MC_SESSION_DAILY_HOUR': '-1'}):
            sid = self.be.active_id(); self.be._goal_state[sid] = state('faire le tri')
            import sqlite3
            c = sqlite3.connect(self.db); c.execute('update messages set ts = ts - 18000'); c.commit(); c.close()
            r = self.be.send(sid, 'on reprend', 'imac-mc-g0000003')
            self.assertIsNone(r['rotated']); self.assertEqual(r['session'], sid)
            self.wait_for(lambda: any(x[0] == 'assistant' for x in self.texts(sid)))
            c = sqlite3.connect(self.db); c.execute('update messages set ts = ts - 18000'); c.commit(); c.close()
            self.be._goal_state[sid] = {'status': 'done'}
            r2 = self.be.send(sid, 'suite', 'imac-mc-g0000004')
            new = r2['session']; self.assertNotEqual(new, sid)
            self.wait_for(lambda: any(x[0] == 'assistant' for x in self.texts(new)))


class GoalUiStaticTests(unittest.TestCase):
    def test_interface_has_goal_card_and_actions(self):
        root = Path(__file__).resolve().parents[1]
        js = (root / 'web' / 'app.js').read_text(encoding='utf-8')
        css = (root / 'web' / 'alpha.css').read_text(encoding='utf-8')
        self.assertIn('function goalCard(', js)
        self.assertIn('out.kind === "goal"', js)
        self.assertIn('"/model", "/reasoning", "/goal"', js)      # choisir /goal dans le menu laisse saisir le texte
        for label in ('⏸ Pause', '▶ Reprendre', '🗑 Effacer'):
            self.assertIn(label, js)
        self.assertIn('/goal pause', js); self.assertIn('/goal resume', js); self.assertIn('/goal clear', js)
        self.assertIn('.goal-actions .btn', css); self.assertIn('min-height:48px', css)
        self.assertIn('prefers-reduced-motion', css)


if __name__ == '__main__':
    unittest.main()
