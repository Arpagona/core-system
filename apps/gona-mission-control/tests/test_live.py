"""Mode vocal Live : fonctions pures du client (node), voix locale (faux processus), consigne d'oral, barge-in, HTTP."""
import http.client, json, shutil, subprocess, sys, tempfile, textwrap, threading, time, unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
import live_voice
import server
from test_backend_api import ApiBackendTests, FakeHermes


def wav(seconds=1.0, rate=16000, ch=1, bits=16):
    n = int(rate * seconds) * ch * bits // 8
    h = (b'RIFF' + (36 + n).to_bytes(4, 'little') + b'WAVEfmt ' + (16).to_bytes(4, 'little') + (1).to_bytes(2, 'little') + ch.to_bytes(2, 'little')
         + rate.to_bytes(4, 'little') + (rate * ch * bits // 8).to_bytes(4, 'little') + (ch * bits // 8).to_bytes(2, 'little') + bits.to_bytes(2, 'little')
         + b'data' + n.to_bytes(4, 'little'))
    return h + b'\0' * n


FAKE_WORKER = textwrap.dedent('''
    import json, sys
    inp, out = sys.stdin.buffer, sys.stdout.buffer
    while True:
        line = inp.readline()
        if not line: break
        req = json.loads(line); data = inp.read(req['n'])
        if req['op'] == 'stt':
            if b'CRASH' in data: sys.exit(1)
            res, body = {'ok': True, 'text': 'bonjour test'}, b''
        elif req['op'] == 'tts':
            body = b'RIFF' + data; res = {'ok': True, 'n': len(body)}
        else:
            res, body = {'ok': False, 'error': 'inconnu'}, b''
        out.write(json.dumps(res).encode() + b'\\n' + body); out.flush()
''')


class PureClientTests(unittest.TestCase):
    def setUp(self):
        if not shutil.which('node'):
            self.skipTest('node indisponible')

    def run_js(self, code):
        script = "const m=require(%s);%s" % (json.dumps(str(ROOT / 'web/live.js')), code)
        return json.loads(subprocess.check_output(['node', '-e', script], text=True, timeout=15))

    def test_sentences_stream(self):
        r = self.run_js("process.stdout.write(JSON.stringify(m.splitSentences('Bonjour Thibaud. Il fait 20.5 degrés, M. Dupont arrive ? Oui. ', false, true)))")
        self.assertEqual(r['sentences'], ['Bonjour Thibaud.', 'Il fait 20.5 degrés, M. Dupont arrive ?'])
        self.assertEqual(r['rest'], 'Oui. ')

    def test_app_call_contract(self):
        # Appli Android ≥ v0.15 : le Live est un appel (AndroidLiveCall) ; la page garde le contrat avec l'appli.
        js = (ROOT / 'web/live.js').read_text(encoding='utf-8'); html = (ROOT / 'web/index.html').read_text(encoding='utf-8')
        for token in ('AndroidLiveCall', 'call.begin()', 'call.end()', 'call.state(', 'call.muted(', 'mute: setMuted', 'app-call'):
            self.assertIn(token, js)
        self.assertIn('id="live-mute"', html); self.assertIn('id="live-end"', html)
        self.assertIn('.app-call .live-bar', (ROOT / 'web/alpha.css').read_text(encoding='utf-8'))

    def test_stream_follows_rotated_session(self):
        # Cause de la voix absente (07/12) : au 1er envoi après une longue inactivité, MC tourne la session ; la réponse part sur la
        # NOUVELLE session alors que le flux du Live écoutait l'ancienne. Le Live doit suivre `session` renvoyée par /api/chat.
        js = (ROOT / 'web/live.js').read_text(encoding='utf-8')
        for token in ('function openStream(sid, follow)', 'function followSession(s)', 'followSession(d.session)', 'openStream(MC.session(), false)'):
            self.assertIn(token, js)
        self.assertNotIn('es = new EventSource("/api/stream?id=" + encodeURIComponent(MC.session()))', js)   # un seul point d'ouverture du flux
        self.assertIn('ROTATE', (ROOT / 'tests/e2e/live_e2e.mjs').read_text(encoding='utf-8'))   # banc navigateur du cas rotation

    def test_live_wait_and_approval_are_spoken_never_silent(self):
        # Silence du 26/12/2026 : autorisation en attente sans surface ni voix. Le Live dit ce qu'il attend,
        # affiche visiblement une panne de voix, et ne compte pas ses phrases d'état comme la réponse du tour.
        js = (ROOT / 'web/live.js').read_text(encoding='utf-8')
        for token in ('function controlPhrase(prompt)', 'function waitPhrase(pendingControl)', 'function announce(text)',
                      'd.type === "control"', 'd.type === "control_settled"', 'function voiceFailed(text)',
                      'Voix indisponible · la réponse est écrite dans le fil', 'function waitTick()', 'WAIT_FIRST_MS = 12000',
                      'enqueue(text, true)'):
            self.assertIn(token, js)
        self.assertNotIn("queue.push({ p, g }); pump();", js)   # une synthèse en échec ne disparaît plus en silence
        r = self.run_js("process.stdout.write(JSON.stringify([m.controlPhrase({description:'Écrire dans un fichier protégé', command:'patch SOUL.md'}),"
                        "m.controlPhrase({}), m.waitPhrase({}), m.waitPhrase(null)]))")
        self.assertIn('Écrire dans un fichier protégé', r[0]); self.assertIn('Autoriser ou Refuser', r[0])
        self.assertIn('J’ai besoin de ton accord', r[1]); self.assertIn('J’attends ton accord dans le fil', r[2])
        self.assertIn('Je travaille encore', r[3])

    def test_native_pcm_base64_to_float(self):
        # PCM16 little-endian : 0, 16384, -16384, 32767, -32768 → micro natif Android (AndroidLiveMic.onPcm)
        import base64, struct
        b64 = base64.b64encode(struct.pack('<5h', 0, 16384, -16384, 32767, -32768)).decode()
        r = self.run_js("process.stdout.write(JSON.stringify(Array.from(m.b64ToFloat(%s))))" % json.dumps(b64))
        self.assertEqual(r[:3], [0, 0.5, -0.5]); self.assertAlmostEqual(r[3], 32767 / 32768); self.assertEqual(r[4], -1)

    # --- Voix côté téléphone (appli ≥ v0.19) : niveau, anti-écrêtage, sortie audio -------------------------------------------
    SPEECH_JS = """const sr=24000,n=sr*2,x=new Float32Array(n);
      // signal « parole » : fondamentale 140 Hz + harmoniques, enveloppe syllabique 4 Hz, 0,06 d'amplitude crête de base
      for(let i=0;i<n;i++){const t=i/sr,env=Math.max(0,Math.sin(2*Math.PI*4*t))**2;let v=0;for(let h=1;h<=12;h++)v+=Math.sin(2*Math.PI*140*h*t)/h;x[i]=v*env*AMP;}"""

    def shape(self, amp, profile):
        code = self.SPEECH_JS.replace('AMP', str(amp)) + "const r=m.shapeVoice(x,sr,%s);let over=0,nan=0;for(const v of r.out){if(Math.abs(v)>1)over++;if(!Number.isFinite(v))nan++;}process.stdout.write(JSON.stringify({s:r.stats,over,nan,fadeIn:Math.abs(r.out[0]),fadeOut:Math.abs(r.out[r.out.length-1])}))" % json.dumps(profile)
        return self.run_js(code)

    def test_voice_levels_hit_target_without_clipping(self):
        for amp in (0.02, 0.05, 0.12):                      # voix faible, normale, déjà forte
            r = self.shape(amp, 'speaker'); s = r['s']
            self.assertLessEqual(s['outPeak'], -0.99, (amp, s))   # jamais au-dessus du plafond −1 dBFS
            self.assertEqual((r['over'], r['nan']), (0, 0))
            self.assertLess(s['limited'], 0.05, (amp, s))         # le limiteur ne travaille que sur quelques crêtes
            if s['inRms'] < -22: self.assertGreater(s['outRms'], s['inRms'] + 5)   # une voix faible est réellement remontée
            self.assertAlmostEqual(r['fadeIn'], 0, places=6); self.assertAlmostEqual(r['fadeOut'], 0, places=6)   # pas de claquement

    def test_earpiece_profile_is_quieter_and_capped(self):
        spk = self.shape(0.05, 'speaker')['s']; ear = self.shape(0.05, 'earpiece')['s']
        self.assertLessEqual(ear['outPeak'], -7.99)                 # écouteur : crête ≤ −8 dBFS
        self.assertLess(ear['outRms'], spk['outRms'] - 5)           # et nettement plus bas que le haut-parleur
        loud = self.shape(0.9, 'earpiece')['s']                      # même un signal très fort reste plafonné
        self.assertLessEqual(loud['outPeak'], -7.99)

    def test_voice_gain_is_bounded_and_silence_stays_silent(self):
        r = self.run_js("const x=new Float32Array(24000).fill(0.0001);const r=m.shapeVoice(x,24000,'speaker');process.stdout.write(JSON.stringify({g:r.stats.gainDb,p:r.stats.outPeak}))")
        self.assertLessEqual(r['g'], 15.0001); self.assertLess(r['p'], -40)   # un souffle n'est pas amplifié en bruit fort
        r = self.run_js("const r=m.shapeVoice(new Float32Array(0),24000,'speaker');process.stdout.write(JSON.stringify({ok:r.stats===null}))")
        self.assertTrue(r['ok'])

    def test_profile_selection_follows_the_real_route(self):
        r = self.run_js("process.stdout.write(JSON.stringify(['earpiece','speaker','bluetooth','wired','aucun'].map(m.profileFor)))")
        self.assertEqual(r, ['earpiece', 'speaker', 'media', 'media', 'media'])

    def test_pcm16_base64_roundtrip_for_native_speaker(self):
        import base64, struct
        r = self.run_js("process.stdout.write(JSON.stringify(m.floatToB64(new Float32Array([0,0.5,-0.5,1,-1,2]))))")
        self.assertEqual(struct.unpack('<6h', base64.b64decode(r)), (0, 16384, -16383, 32767, -32767, 32767))   # borné, jamais de débordement

    def test_route_contract_page_side(self):
        # Contrat page ↔ appli v0.19 : état réel relu, refus visible, retour au haut-parleur, lecture native vidée à l'interruption.
        js = (ROOT / 'web/live.js').read_text(encoding='utf-8'); html = (ROOT / 'web/index.html').read_text(encoding='utf-8'); css = (ROOT / 'web/alpha.css').read_text(encoding='utf-8')
        for token in ('call.route()', 'call.setEarpiece(want)', 'AndroidLiveSpeaker', 'spk.open(', 'spk.play(id', 'spk.stop()', 'MCLiveSpk', 'MCLive.route', 'route: setRoute',
                      'Écouteur indisponible', 'Volume d’appel bas', 'aria-pressed', 'hasRoute', 'shapeVoice(buffer.getChannelData(0)'):
            self.assertIn(token.replace('MCLive.route', 'route: setRoute'), js, token)
        self.assertIn('id="live-route"', html); self.assertIn('id="live-route-note"', html)
        self.assertIn('#live-route', css)
        # web et iMac : aucune mise en forme de la voix hors appli (hasRoute exige AndroidLiveCall + AndroidLiveSpeaker)
        self.assertIn('const hasRoute = !!(call && spk &&', js)
        self.assertNotIn('window.AndroidLiveSpeaker.play(', js)

    def test_final_flushes_and_cleans(self):
        r = self.run_js("process.stdout.write(JSON.stringify(m.splitSentences('**Fait** : voir [le lien](http://x.test/a) ```code``` ok', true, false)))")
        self.assertEqual(r['sentences'], ['Fait : voir le lien ok']); self.assertEqual(r['rest'], '')

    def test_first_sentence_cut_early_on_long_text(self):
        long = 'Je regarde ton agenda pour trouver un créneau libre, puis je te propose deux options claires pour la semaine prochaine'
        r = self.run_js("process.stdout.write(JSON.stringify(m.splitSentences(%s, false, true)))" % json.dumps(long))
        self.assertTrue(r['sentences'] and len(r['sentences'][0]) < len(long))

    def test_only_punctuation_is_not_spoken(self):
        r = self.run_js("process.stdout.write(JSON.stringify(m.splitSentences('... \\n ', true, false)))")
        self.assertEqual(r['sentences'], [])

    def test_wav_header(self):
        r = self.run_js("const b=Buffer.from(m.encodeWav(new Int16Array(16000),16000));process.stdout.write(JSON.stringify({n:b.length,riff:b.slice(0,4).toString(),rate:b.readUInt32LE(24),ch:b.readUInt16LE(22)}))")
        self.assertEqual(r, {'n': 44 + 32000, 'riff': 'RIFF', 'rate': 16000, 'ch': 1})

    def test_vad_start_end_and_noise_floor(self):
        r = self.run_js("""const v=new m.Vad();const ev=[];
          for(let i=0;i<30;i++){const e=v.push(0.004,43);if(e)ev.push('b'+i+e);}
          for(let i=0;i<10;i++){const e=v.push(0.2,43);if(e)ev.push('s'+i+e);}
          for(let i=0;i<30;i++){const e=v.push(0.004,43);if(e)ev.push('e'+i+e);}
          process.stdout.write(JSON.stringify(ev))""")
        self.assertEqual([x[-3:] for x in r], ['art', 'end']); self.assertTrue(r[0].startswith('s'))   # pas de départ sur le bruit de fond
        self.assertTrue(r[1].startswith('e1'))   # fin après ~750 ms de silence (≈ 18 trames), pas avant

    def test_vad_boost_needs_longer_and_louder(self):
        r = self.run_js("""const v=new m.Vad();v.boost=2;let n=0;let ev=null;
          for(let i=0;i<4;i++){ev=v.push(0.02,43);n+=ev?1:0;}
          process.stdout.write(JSON.stringify({n}))""")
        self.assertEqual(r['n'], 0)   # souffle de 170 ms juste au-dessus du seuil normal : pas de barge-in


class LiveVoiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); p = Path(self.tmp.name) / 'w.py'; p.write_text(FAKE_WORKER)
        self.lv = live_voice.LiveVoice([sys.executable, str(p)])
    def tearDown(self):
        self.lv.stop(); self.tmp.cleanup()

    def test_valid_wav(self):
        self.assertTrue(live_voice.valid_wav(wav()))
        self.assertFalse(live_voice.valid_wav(wav(rate=44100))); self.assertFalse(live_voice.valid_wav(wav(ch=2)))
        self.assertFalse(live_voice.valid_wav(b'RIFF' + b'x' * 100)); self.assertFalse(live_voice.valid_wav(b''))
        self.assertFalse(live_voice.valid_wav(wav(seconds=100)))

    def test_speakable(self):
        t = live_voice.speakable('**Salut** [ici](http://a.b) https://x.y ```print(1)``` MEDIA:/tmp/a.png 😀 fini')
        self.assertEqual(t, 'Salut ici fini')

    def test_stt_tts_and_single_process(self):
        self.assertEqual(self.lv.stt(wav()), 'bonjour test')
        self.assertEqual(self.lv.tts('Il est huit heures.'), b'RIFFIl est huit heures.')
        self.assertEqual(self.lv.starts, 1)
        with self.assertRaises(ValueError): self.lv.stt(b'pas un wav')
        with self.assertRaises(ValueError): self.lv.tts('```x``` ')

    def test_worker_crash_is_restarted_once(self):
        self.lv.stt(wav()); first = self.lv.proc.pid
        crash = bytearray(wav()); crash[60:65] = b'CRASH'
        with self.assertRaises(RuntimeError): self.lv.stt(bytes(crash))   # crash aux deux essais : erreur lisible
        self.assertEqual(self.lv.stt(wav()), 'bonjour test'); self.assertNotEqual(self.lv.proc.pid, first)

    def test_idle_reaper_frees_memory(self):
        self.lv.stt(wav()); self.lv.last = time.time() - live_voice.IDLE_S - 5; self.lv.reap_idle(); self.assertIsNone(self.lv.proc)
        self.assertEqual(self.lv.stt(wav()), 'bonjour test')


class LiveBackendTests(ApiBackendTests):
    """Hérite du banc backend (faux moteur) : on n'exécute que les tests Live ci-dessous."""
    def test_live_turn_gets_spoken_style_and_same_session(self):
        sid = self.be.active_id()
        self.be.send(sid, 'dicté', 'imac-mc-live0001', live=True); self.wait(sid, 'imac-mc-live0001')
        self.be.send(sid, 'tapé', 'imac-mc-text0001'); self.wait(sid, 'imac-mc-text0001')
        runs = list(FakeHermes.runs.values())
        self.assertIn('[Mode vocal Live]', runs[0]['instructions'] or '')
        self.assertNotIn('Mode vocal Live', runs[1]['instructions'] or '')   # le mode standard ne change pas
        self.assertEqual(runs[0]['session'], runs[1]['session'])              # même session Hermes = mémoire commune
        self.assertEqual([m['text'] for m in self.be.messages(sid)['messages'] if m['role'] == 'user'], ['dicté', 'tapé'])

    def test_live_turn_uses_light_reasoning_unless_user_set_one(self):
        sid = self.be.active_id()
        self.be.send(sid, 'dicté', 'imac-mc-live0003', live=True); self.wait(sid, 'imac-mc-live0003')
        self.be.send(sid, 'tapé', 'imac-mc-text0003'); self.wait(sid, 'imac-mc-text0003')
        runs = list(FakeHermes.runs.values())
        self.assertEqual(runs[0]['model_options'], {'reasoning': {'enabled': True, 'effort': 'low'}})   # latence : raisonnement léger en vocal
        self.assertIsNone(runs[1]['model_options'])                                                     # le chat tapé ne change pas

    def test_interrupt_stops_running_turn_only(self):
        sid = self.be.active_id()
        self.assertEqual(self.be.interrupt(sid), {'ok': True, 'stopped': False})   # rien à arrêter
        self.be.send(sid, 'lent', 'imac-mc-live0002', live=True)
        end = time.time() + 5
        while time.time() < end and not (self.be._live.get(sid) or {}).get('run_id'): time.sleep(0.05)
        self.assertEqual(self.be.interrupt(sid), {'ok': True, 'stopped': True})
        self.wait(sid, 'imac-mc-live0002')
        self.assertEqual(FakeHermes.runs['run_1']['status'], 'cancelled')

    # on neutralise les tests hérités pour ne pas les rejouer ici
    for _n in [n for n in dir(ApiBackendTests) if n.startswith('test_')]:
        locals()[_n] = None
    del _n


class LiveHttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); p = Path(self.tmp.name) / 'w.py'; p.write_text(FAKE_WORKER)
        self.lv = live_voice.LiveVoice([sys.executable, str(p)])
        self.ps = [patch.object(server, 'LIVE', self.lv), patch.object(server, 'TOKEN', 'fixture-token'), patch.object(server, 'COOKIE', 'c'),
                   patch.object(server, 'API', None)]
        for p_ in self.ps: p_.start()
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
    def tearDown(self):
        self.http.shutdown(); self.http.server_close()
        for p in reversed(self.ps): p.stop()
        self.lv.stop(); self.tmp.cleanup()
    def post(self, path, body, ctype, auth=True):
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port)
        h = {'X-Gona': '1', 'Content-Type': ctype}
        if auth: h['X-MC-Token'] = 'fixture-token'
        c.request('POST', path, body, h); r = c.getresponse(); raw = r.read(); c.close(); return r.status, r.getheader('Content-Type'), raw

    def test_stt_and_tts_routes(self):
        st, _, raw = self.post('/api/live/stt', wav(), 'audio/wav'); self.assertEqual((st, json.loads(raw)['text']), (200, 'bonjour test'))
        st, ct, raw = self.post('/api/live/tts', json.dumps({'text': 'Salut Thibaud.'}).encode(), 'application/json')
        self.assertEqual((st, ct, raw), (200, 'audio/wav', b'RIFFSalut Thibaud.'))

    def test_auth_and_input_checks(self):
        self.assertEqual(self.post('/api/live/stt', wav(), 'audio/wav', auth=False)[0], 401)
        self.assertEqual(self.post('/api/live/stt', b'x' * 100, 'audio/wav')[0], 400)
        self.assertEqual(self.post('/api/live/tts', b'{"text": ""}', 'application/json')[0], 400)

    def test_disabled_without_worker(self):
        with patch.object(server, 'LIVE', None):
            self.assertEqual(self.post('/api/live/stt', wav(), 'audio/wav')[0], 404)


if __name__ == '__main__':
    unittest.main()
