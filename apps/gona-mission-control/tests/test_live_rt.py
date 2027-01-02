"""Live rapide (voie A) : jeton Codex en lecture seule, offre WebRTC relayée, repli, réglage désactivé par défaut, échanges directs."""
import base64, http.client, json, os, shutil, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
import live_rt
import server
from test_backend_api import ApiBackendTests, FakeHermes


def jwt(exp):
    b = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b'=').decode()
    return '%s.%s.sig' % (b({'alg': 'none'}), b({'exp': exp}))


class RtBase(unittest.TestCase):
    def setUp(self):
        self.tmp_rt = tempfile.TemporaryDirectory(); self.auth = Path(self.tmp_rt.name) / 'auth.json'
        self.write_token(jwt(time.time() + 3600))
        self.calls = []
        self.rt = live_rt.LiveRealtime(self.auth, self.fake_post)
        self.mint_error = self.calls_error = None
    def tearDown(self): self.tmp_rt.cleanup()
    def write_token(self, tok):
        self.auth.write_text(json.dumps({'providers': {'openai-codex': {'tokens': {'access_token': tok, 'refresh_token': 'r'}}}}))
    def fake_post(self, url, headers, data, timeout):
        self.calls.append((url, headers, data))
        if url.endswith('/client_secrets'):
            if self.mint_error: raise self.mint_error
            return 200, json.dumps({'value': 'ek_test_secret', 'expires_at': 1}).encode()
        if self.calls_error: raise self.calls_error
        return 200, b'v=0\r\nanswer'


class RtServiceTests(RtBase):
    def test_offer_mints_then_relays_sdp_with_server_side_session(self):
        r = self.rt.offer('v=0\r\noffer')
        self.assertEqual(r['sdp'], 'v=0\r\nanswer')
        (u1, h1, d1), (u2, h2, d2) = self.calls
        self.assertTrue(u1.endswith('/realtime/client_secrets')); self.assertTrue(h1['Authorization'].startswith('Bearer eyJ'))
        s = json.loads(d1)['session']
        self.assertEqual(s['tools'][0]['name'], 'delegate_to_hermes'); self.assertEqual(s['audio']['input']['transcription']['language'], 'fr')
        self.assertIn('delegate_to_hermes', s['instructions'])
        self.assertTrue(u2.endswith('/realtime/calls')); self.assertEqual(h2['Authorization'], 'Bearer ek_test_secret'); self.assertEqual(d2, b'v=0\r\noffer')

    def test_no_api_key_no_refresh_no_payment_in_source(self):
        src = (ROOT / 'live_rt.py').read_text()
        for bad in ('OPENAI_API_KEY', 'refresh_token', 'oauth/token', '/billing', 'sk-'):
            self.assertNotIn(bad, src)

    def test_token_missing_or_expired(self):
        self.write_token(jwt(time.time() - 10))
        with self.assertRaises(live_rt.RtError) as c: self.rt.offer('v=0\r\no')
        self.assertEqual(c.exception.code, 'token_expired'); self.assertEqual(self.calls, [])
        self.auth.unlink()
        with self.assertRaises(live_rt.RtError) as c: self.rt.offer('v=0\r\no')
        self.assertEqual(c.exception.code, 'no_token'); self.assertFalse(self.rt.available())

    def test_token_file_is_never_written(self):
        before = self.auth.read_bytes(); mt = self.auth.stat().st_mtime_ns
        self.rt.offer('v=0\r\no'); self.assertEqual((self.auth.read_bytes(), self.auth.stat().st_mtime_ns), (before, mt))

    def test_quota_and_401_trigger_cooldown_then_no_call(self):
        self.mint_error = live_rt.RtError('insufficient_quota', 429)
        with self.assertRaises(live_rt.RtError) as c: self.rt.offer('v=0\r\no')
        self.assertEqual(c.exception.code, 'insufficient_quota'); n = len(self.calls)
        with self.assertRaises(live_rt.RtError) as c: self.rt.offer('v=0\r\no')
        self.assertEqual((c.exception.code, len(self.calls)), ('cooldown', n))   # pas de martèlement

    def test_server_error_no_cooldown_and_network_error(self):
        self.calls_error = live_rt.RtError('http_503', 503)
        with self.assertRaises(live_rt.RtError) as c: self.rt.offer('v=0\r\no')
        self.assertEqual(c.exception.code, 'http_503'); self.assertEqual(self.rt.cooldown_until, 0.0)
        self.calls_error = live_rt.RtError('network')
        with self.assertRaises(live_rt.RtError): self.rt.offer('v=0\r\no')

    def test_rejects_bad_sdp_and_kill_switch(self):
        for bad in (None, '', 'x' * 10, 'v=0' + 'a' * live_rt.MAX_SDP):
            with self.assertRaises(live_rt.RtError): self.rt.offer(bad)
        with patch.dict(os.environ, {'GONA_MC_LIVE_RT': '0'}):
            self.assertFalse(self.rt.available())
            with self.assertRaises(live_rt.RtError) as c: self.rt.offer('v=0\r\no')
            self.assertEqual(c.exception.code, 'disabled')


class RtBackendTests(ApiBackendTests):
    def test_direct_exchange_is_in_thread_and_recalled_once_to_hermes(self):
        sid = self.be.active_id()
        self.assertTrue(self.be.note_live_exchange(sid, 'Bonjour GONA', 'Bonjour Thibaud !', 'resp_0001')['stored'])
        self.assertFalse(self.be.note_live_exchange(sid, 'Bonjour GONA', 'Bonjour Thibaud !', 'resp_0001')['stored'])   # idempotent
        msgs = [(m['role'], m['text']) for m in self.be.messages(sid)['messages']]
        self.assertEqual(msgs, [('user', 'Bonjour GONA'), ('assistant', 'Bonjour Thibaud !')])
        self.be.send(sid, 'Quelle heure ?', 'imac-mc-liveA0001', live=True); self.wait(sid, 'imac-mc-liveA0001')
        self.be.send(sid, 'Merci', 'imac-mc-liveA0002', live=True); self.wait(sid, 'imac-mc-liveA0002')
        r1, r2 = FakeHermes.runs['run_1']['input'], FakeHermes.runs['run_2']['input']
        self.assertIn('Échanges vocaux directs', r1); self.assertIn('Bonjour GONA', r1); self.assertTrue(r1.endswith('Quelle heure ?'))
        self.assertNotIn('Échanges vocaux directs', r2)   # rappelé une seule fois
        self.assertEqual(self.be.note_live_exchange(sid, '', 'x', 'resp_0002'), {'ok': True, 'stored': False})

    for _n in [n for n in dir(ApiBackendTests) if n.startswith('test_') and n != 'test_direct_exchange_is_in_thread_and_recalled_once_to_hermes']:
        locals()[_n] = None
    del _n


class RtHttpTests(RtBase, ApiBackendTests):
    """Routes HTTP avec un vrai backend (faux moteur) et un faux Realtime."""
    def setUp(self):
        ApiBackendTests.setUp(self); RtBase.setUp(self)
        self.ps = [patch.object(server, 'API', self.be), patch.object(server, 'RT', self.rt), patch.object(server, 'LIVE', object()),
                   patch.object(server, 'TOKEN', 'fixture-token'), patch.object(server, 'COOKIE', 'c')]
        for p in self.ps: p.start()
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
    def tearDown(self):
        self.http.shutdown(); self.http.server_close()
        for p in reversed(self.ps): p.stop()
        RtBase.tearDown(self); ApiBackendTests.tearDown(self)
    def call(self, method, path, body=None, auth=True):
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port)
        h = {'X-Gona': '1', 'Content-Type': 'application/json'}
        if auth: h['X-MC-Token'] = 'fixture-token'
        c.request(method, path, json.dumps(body) if body is not None else None, h); r = c.getresponse(); raw = r.read(); c.close()
        return r.status, json.loads(raw)

    def test_fast_is_off_by_default_and_offer_refused_until_enabled(self):
        st, me = self.call('GET', '/api/me')
        self.assertEqual(me['live_fast'], {'available': True, 'enabled': False})   # désactivé par défaut
        st, d = self.call('POST', '/api/live/rt/offer', {'sdp': 'v=0\r\no'})
        self.assertEqual((st, d['fallback'], d['reason']), (409, True, 'disabled')); self.assertEqual(self.calls, [])   # aucun appel externe
        self.assertEqual(self.call('POST', '/api/live/fast', {'enabled': True})[1]['enabled'], True)
        self.assertEqual(self.call('GET', '/api/me')[1]['live_fast']['enabled'], True)
        st, d = self.call('POST', '/api/live/rt/offer', {'sdp': 'v=0\r\no'}); self.assertEqual((st, d['sdp']), (200, 'v=0\r\nanswer'))
        self.assertEqual(self.call('POST', '/api/live/fast', {'enabled': False})[1]['enabled'], False)
        self.assertEqual(self.call('POST', '/api/live/rt/offer', {'sdp': 'v=0\r\no'})[0], 409)

    def test_offer_failure_returns_fallback_json_without_secret(self):
        self.call('POST', '/api/live/fast', {'enabled': True}); self.mint_error = live_rt.RtError('insufficient_quota', 429, 'secret ek_zzz')
        st, d = self.call('POST', '/api/live/rt/offer', {'sdp': 'v=0\r\no'})
        self.assertEqual((st, d), (502, {'fallback': True, 'reason': 'insufficient_quota'}))

    def test_auth_required_and_transcript_route(self):
        self.assertEqual(self.call('POST', '/api/live/fast', {'enabled': True}, auth=False)[0], 401)
        self.assertEqual(self.call('POST', '/api/live/rt/offer', {'sdp': 'v=0\r\no'}, auth=False)[0], 401)
        sid = self.be.active_id()
        st, d = self.call('POST', '/api/live/rt/transcript', {'id': sid, 'user': 'Salut', 'assistant': 'Salut !', 'key': 'resp_abc123'})
        self.assertEqual((st, d['stored']), (200, True))
        self.assertEqual(self.call('POST', '/api/live/rt/transcript', {'id': sid, 'user': 'a', 'assistant': 'b', 'key': 'x y'})[0], 400)

    def test_no_rt_on_telegram_backend(self):
        with patch.object(server, 'RT', None):
            self.assertEqual(self.call('GET', '/api/me')[1]['live_fast'], {'available': False, 'enabled': False})
            self.assertEqual(self.call('POST', '/api/live/fast', {'enabled': True})[0], 404)

    for _n in [n for n in dir(ApiBackendTests) if n.startswith('test_') and n not in ('test_fast_is_off_by_default_and_offer_refused_until_enabled', 'test_offer_failure_returns_fallback_json_without_secret', 'test_auth_required_and_transcript_route', 'test_no_rt_on_telegram_backend')]:
        locals()[_n] = None
    del _n


class RtClientTests(unittest.TestCase):
    def setUp(self):
        if not shutil.which('node'): self.skipTest('node indisponible')
    def js(self, code):
        script = "const m=require(%s);%s" % (json.dumps(str(ROOT / 'web/live-rt.js')), code)
        return json.loads(subprocess.check_output(['node', '-e', script], text=True, timeout=15))

    def test_fallback_reasons(self):
        r = self.js("process.stdout.write(JSON.stringify([m.fallbackReason({type:'error',error:{code:'insufficient_quota'}}),"
                    "m.fallbackReason({type:'response.done',response:{status:'failed',status_details:{error:{code:'server_error'}}}}),"
                    "m.fallbackReason({type:'response.done',response:{status:'completed'}}), m.fallbackReason({type:'session.created'}),"
                    "m.BENIGN.test('response_cancel_not_active')]))")
        self.assertEqual(r, ['insufficient_quota', 'server_error', None, None, True])

    def test_function_calls_and_texts(self):
        resp = {'output': [{'type': 'function_call', 'call_id': 'c1', 'name': 'delegate_to_hermes', 'arguments': '{"request":"quelle heure ?"}'},
                           {'type': 'message', 'content': [{'type': 'output_audio', 'transcript': 'Je regarde.'}]}]}
        r = self.js("const r=%s;process.stdout.write(JSON.stringify([m.functionCalls(r),m.assistantText(r),m.forModel('**Il** est [10h](http://x.y) ```c``` MEDIA:/a.png fin')]))" % json.dumps(resp))
        self.assertEqual(r[0], [{'call_id': 'c1', 'name': 'delegate_to_hermes', 'args': {'request': 'quelle heure ?'}}])
        self.assertEqual(r[1], 'Je regarde.'); self.assertEqual(r[2], 'Il est 10h fin')

    def test_promise_without_tool_is_detected(self):
        # Cas réel du 26/12/2026 à 17:51:34 : « Je viens de lancer la vérification, je te tiens au courant dès que j'ai la réponse. »
        # dit en réponse à « Mhm. » sans appeler delegate_to_hermes → promesse sans action, corrigée à voix haute.
        bad = ["Je viens de lancer la vérification, je te tiens au courant dès que j'ai la réponse.",
               "J'ai lancé la recherche, je te préviens dès que possible.", "Je vérifie ça tout de suite.",
               "Je m'en occupe, je te tiens au courant.", "Je vais chercher dans tes mails."]
        good = ["Bonjour Thibaud !", "Oui, je suis là.", "Ça travaille encore.", "Il est dix heures et quart.",
                "Je ne trouve pas ce fichier.", "Merci, à tout à l'heure."]
        r = self.js("const cases=%s;process.stdout.write(JSON.stringify([cases.bad.map(m.promiseClaim), cases.good.map(m.promiseClaim)]))"
                    % json.dumps({'bad': bad, 'good': good}))
        self.assertEqual(r[0], [True] * len(bad)); self.assertEqual(r[1], [False] * len(good))
        js = (ROOT / 'web/live-rt.js').read_text(encoding='utf-8')
        for token in ('function promiseClaim(text)', 'function fixPromise()', 'conversation.item.create', 'response.create', 'promiseGuard'):
            self.assertIn(token, js)

    def test_instructions_forbid_unbacked_promises(self):
        cfg = live_rt.session_config()['session']
        self.assertIn('delegate_to_hermes', cfg['instructions'])
        for token in ('jamais', 'je viens de lancer', 'je te tiens au courant', 'toujours dessus'):
            self.assertIn(token, cfg['instructions'])


if __name__ == '__main__':
    unittest.main()
