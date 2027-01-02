"""Échecs anciens du mode Live (23/12 et 21/12/2026) : causes prouvées et rejouées.

Cas 1 — 23/12/2026 12:42 : trois messages vocaux en 26 s. Le 2e et le 3e rejoignent le tour en cours (steer).
Hermes répond au 1er message (266 car.) puis tente de livrer cette réponse par un `send()` que l'API server ne
porte pas : la réponse est perdue (« Queued-lane final send … failed »). Seule la sortie finale du run (220 car.)
revenait à Mission Control, rattachée au 1er message ; les deux messages suivants n'avaient aucune réponse propre.
Correctif : les réponses déjà dites avant un outil sont gardées quand un message a rejoint le tour, et chacune
retrouve le message qu'elle a répondu.

Cas 2 — 21/12/2026 08:25 : un barge-in du Live arrête le tour pendant le rappel Hindsight (api_calls=0) ; Hermes
rend « ⚠️ Your message was interrupted before processing started (likely by a recent /stop)… », que le fil
affichait comme la réponse de GONA. Correctif : ce texte n'est jamais une réponse ; le fil montre « Tour interrompu. ».
Le fichier web/live.js coupe aussi le reste de la voix du tour précédent quand un nouvel énoncé part : elle ne
relance plus l'état « speaking » qui faisait croire à un barge-in (arrêt du tour qui venait de démarrer).
"""
import json, shutil, sqlite3, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
import http.server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
import backend_api
from test_backend_api import FakeHermes

# Textes réels (state.db 234946 et 234954, session mc-8e94f101426a1284f8ba5efe, 23/12/2026)
REPONSE_1 = ('Je partirais sur un ton plus humain, comme une reprise de conversation plutôt qu’une relance commerciale. '
             'Un petit mot personnel, une référence à vos échanges et une proposition sans pression.\n\n'
             'J’ai lancé la réécriture des brouillons dans ce sens, sans rien envoyer.')
REPONSE_FINALE = ('Bien sûr, rien ne sera envoyé. Je prépare une base chaleureuse qui les remercie pour leur implication '
                  'et exprime le plaisir que tu as pris à animer cette formation. Je te laisse ajouter ton petit mot personnel à chacune.')
# Texte réel du 21/12 (chat.db message 2670 / locales en.yaml interrupted_before_start)
AVIS_INTERRUPTION = ('⚠️ Your message was interrupted before processing started (likely by a recent /stop). '
                     'Please send it again.')
AUTRE_AVIS = 'Your request was not processed. Send it again if you still want me to carry it out.'


class CasAnciensHermes(FakeHermes):
    """Faux moteur Hermes : rejoue le flux SSE réel des deux cas (réponse intermédiaire puis outil ; annulation)."""
    gate = threading.Event()

    def do_GET(self):
        parts = self.path.split('/')
        rid = parts[3] if len(parts) > 3 else ''
        run = FakeHermes.runs.get(rid)
        if run and self.path.endswith('/events') and run['input'].startswith(('steamer', 'annule')):
            self.send_response(200); self.send_header('Content-Type', 'text/event-stream'); self.end_headers()

            def ev(o):
                self.wfile.write(('data: ' + json.dumps(o) + '\n\n').encode()); self.wfile.flush()
            if run['input'].startswith('steamer'):
                ev({'event': 'tool.started', 'tool': 'terminal', 'preview': 'mc_task.py'})
                ev({'event': 'tool.completed', 'tool': 'terminal'})
                for part in (REPONSE_1[:120], REPONSE_1[120:]):
                    ev({'event': 'message.delta', 'delta': part})
                self.gate.wait(8)                       # les messages 2 et 3 rejoignent le tour ici
                ev({'event': 'run.steered', 'accepted': True})
                ev({'event': 'tool.started', 'tool': 'terminal', 'preview': 'mc_task.py'})
                ev({'event': 'tool.completed', 'tool': 'terminal'})
                run['status'] = 'completed'; run['output'] = REPONSE_FINALE
                return
            end = time.time() + 8                       # annulation : attend le /stop, puis rend l'avis d'interruption
            while time.time() < end and run['status'] != 'cancelled':
                time.sleep(0.05)
            if run['input'].startswith('annule delta'):
                ev({'event': 'message.delta', 'delta': AVIS_INTERRUPTION})
            else:
                run['output'] = AVIS_INTERRUPTION
            return
        return FakeHermes.do_GET(self)


class EchecsAnciensTests(unittest.TestCase):
    def setUp(self):
        FakeHermes.runs = {}; FakeHermes.keys = {}; FakeHermes.started = 0
        FakeHermes.fail = False; FakeHermes.slow = threading.Event()
        CasAnciensHermes.gate = threading.Event()
        self.fake = http.server.ThreadingHTTPServer(('127.0.0.1', 0), CasAnciensHermes)
        threading.Thread(target=self.fake.serve_forever, daemon=True).start()
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / 'chat.db'
        self.be = backend_api.ApiBackend(self.db, backend_api.HermesClient('http://127.0.0.1:%d' % self.fake.server_port), 'gpt5')

    def tearDown(self):
        self.fake.shutdown(); self.fake.server_close(); self.tmp.cleanup()

    def wait_run(self, sid, t=6):
        end = time.time() + t
        while time.time() < end:
            if (self.be._live.get(sid) or {}).get('run_id'):
                return
            time.sleep(0.02)
        self.fail('tour jamais lancé')

    def wait(self, sid, sub, state='ready', t=8):
        end = time.time() + t
        while time.time() < end:
            if self.be.reply(sid, sub)['state'] == state:
                return
            time.sleep(0.05)
        self.fail('état %s non atteint : %s' % (state, self.be.reply(sid, sub)))

    def stored(self):
        c = sqlite3.connect(self.db); c.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in c.execute("select role,text,submission from messages where conv="
                                               "(select id from conversations where active=1) order by id")]
        finally:
            c.close()

    # -- cas 1 : 23/12/2026 ---------------------------------------------------
    def test_23_12_reponse_intermediaire_gardee_et_rattachee_au_premier_message(self):
        sid = self.be.active_id()
        s1 = 'imac-mc-liveA-af9c252e-f5b7-4418-94cd-158e04f2a622'
        s2 = 'imac-mc-liveA-96fe1dca-7f64-4895-b228-bce3915ad63d'
        s3 = 'imac-mc-liveA-5f1c8f9c-5a74-43f6-bb85-2b471125d66a'
        self.assertEqual(self.be.send(sid, 'steamer : les brouillons ImoMedia sont trop froids', s1, live=True)['state'], 'queued')
        self.wait_run(sid)
        self.assertEqual(self.be.send(sid, 'reprends-les et remercie', s2, live=True)['state'], 'steered')
        self.assertEqual(self.be.send(sid, 'je personnaliserai moi-même', s3, live=True)['state'], 'steered')
        CasAnciensHermes.gate.set()
        for s in (s1, s2, s3):
            self.wait(sid, s)
        msgs = self.stored()
        assistants = [m for m in msgs if m['role'] == 'assistant']
        # Les deux réponses sont gardées : celle du 1er message et la finale (les steers 2 et 3 n'en avaient pas).
        self.assertEqual([m['text'] for m in assistants], [REPONSE_1, REPONSE_FINALE])
        self.assertEqual([m['submission'] for m in assistants], [s1, s2])   # chacune rattachée à son message
        self.assertEqual([self.be.reply(sid, s)['detail'] for s in (s1, s2, s3)], ['done', 'done', 'done'])
        self.assertEqual(FakeHermes.runs['run_1']['steers'], ['reprends-les et remercie', 'je personnaliserai moi-même'])

    def test_sans_steer_le_texte_avant_outil_ne_devient_pas_une_reponse(self):
        sid = self.be.active_id(); sub = 'imac-mc-live0009'
        self.be.send(sid, 'steamer : tour normal sans steer ?', sub, live=True)
        self.wait_run(sid); CasAnciensHermes.gate.set(); self.wait(sid, sub)
        # tour non piloté : la sortie finale reste la seule réponse (comme avant)
        assistants = [m['text'] for m in self.stored() if m['role'] == 'assistant']
        self.assertEqual(assistants, [REPONSE_FINALE])

    # -- cas 2 : 21/12/2026 ---------------------------------------------------
    def _annule(self, text, sub):
        sid = self.be.active_id()
        self.be.send(sid, text, sub, live=True); self.wait_run(sid)
        self.assertEqual(self.be.interrupt(sid), {'ok': True, 'stopped': True})
        self.wait(sid, sub)
        return sid, sub

    def test_21_12_tour_annule_avis_anglais_dans_le_flux_devient_tour_interrompu(self):
        sid, sub = self._annule('annule delta : Voilà, c’est bon, ça marche.', 'imac-mc-live-73ed85f9-f361')
        m = self.stored()[-1]
        self.assertEqual((m['role'], m['text']), ('assistant', 'Tour interrompu.'))
        self.assertNotIn('interrupted', m['text'].lower()); self.assertNotIn('stop', m['text'].lower())
        self.assertEqual(self.be.reply(sid, sub)['detail'], 'cancelled')

    def test_21_12_tour_annule_avis_anglais_en_sortie_devient_tour_interrompu(self):
        sid, sub = self._annule('annule sortie : message coupé avant traitement', 'imac-mc-live-73ed85f9-f362')
        m = self.stored()[-1]
        self.assertEqual((m['role'], m['text']), ('assistant', 'Tour interrompu.'))
        self.assertNotIn('interrupted', m['text'].lower())
        self.assertEqual(self.be.reply(sid, sub)['detail'], 'cancelled')

    def test_avis_interruption_reconnu_sans_toucher_une_vraie_reponse(self):
        self.assertTrue(backend_api.is_interrupt_notice(AVIS_INTERRUPTION))
        self.assertTrue(backend_api.is_interrupt_notice(AUTRE_AVIS))
        self.assertTrue(backend_api.is_interrupt_notice(
            '⚠️ Votre message a été interrompu avant le début du traitement (probablement par un /stop récent). Veuillez le renvoyer.'))
        self.assertFalse(backend_api.is_interrupt_notice(REPONSE_FINALE))
        self.assertFalse(backend_api.is_interrupt_notice('J’ai arrêté le tour avec /stop, comme demandé.'))
        self.assertFalse(backend_api.is_interrupt_notice(''))

    # -- web/live.js : le reste de la voix du tour précédent ne tue plus le tour suivant -------------------------------
    def test_live_js_coupe_le_reste_de_voix_et_ne_repasse_plus_en_speaking(self):
        js = (ROOT / 'web/live.js').read_text(encoding='utf-8')
        body = js[js.index('async function finishUtterance()'):js.index('function setMuted')]
        self.assertIn('stopSpeech();', body)
        self.assertLess(body.index('stopSpeech();'), body.index('fetch("/api/chat"'))   # avant l'envoi du nouveau message
        self.assertEqual(js.count('if (st !== "hearing" && st !== "transcribing") setState("speaking");'), 2)
        self.assertNotIn('if (st !== "hearing") setState("speaking");', js)
        if shutil.which('node'):
            subprocess.check_call(['node', '--check', str(ROOT / 'web/live.js')], timeout=15)


if __name__ == '__main__':
    unittest.main()
