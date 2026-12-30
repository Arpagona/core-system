"""Demandes perdues : aucune demande de Thibaud ne disparaît après un tour en échec (30/12/2026).

Cas réel rejoué (chat.db 3930/3931, conversation 20261230_054003_2736b6bf) : le lien Reel Instagram envoyé à 05:40
a reçu « Operation interrupted: waiting for model response (4.1s elapsed). » (tour arrêté après 134,8 s et 28 appels
API ; gateway.log : « Your request was not processed. Send it again… »), et Mission Control n'a produit aucune alerte,
aucune carte, aucun compte rendu. Correctif :
- le fil dit clairement, en français, que la demande n'a pas été traitée ;
- une alerte (notice `demande_perdue`) et une carte de suivi (board gona, texte d'origine) sont créées ;
- une seule fois par message (source `perdue:<submission>` + clé d'idempotence Kanban) ;
- même traitement pour un message resté sans réponse (tour mort, 5 min) ;
- rien pour les tours normaux, les arrêts demandés par Thibaud, les crons, comptes rendus ou décisions « À toi ».
"""
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
import http.server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
import backend_api
from test_backend_api import FakeHermes

# Valeurs réelles (chat.db, 30/12/2026)
CONV = '20261230_054003_2736b6bf'
SESSION = 'mc-5b6236112c4c82a30c7a527f'
SUB = 'imac-mc-315cfa16-48d4-4c51-9f49-5291ab534c2c'
LIEN = 'https://www.instagram.com/reel/DhhNA6GtOmJ/?knvt=MXIzdWRxN21oa3NwMQ=='
RUN = 'run_9821a7f984114c8488cf070f2e100829'
AVIS_3931 = 'Operation interrupted: waiting for model response (4.1s elapsed).'
AVIS_GATEWAY = 'Your request was not processed. Send it again if you still want me to carry it out.'


class FauxMoteur(FakeHermes):
    """Moteur muet : le flux SSE se ferme sans texte, l'état final vient de /v1/runs/<id>."""
    def do_GET(self):
        parts = self.path.split('/')
        rid = parts[3] if len(parts) > 3 else ''
        run = FakeHermes.runs.get(rid)
        if run is not None and run.get('mute') and self.path.endswith('/events'):
            self.send_response(200); self.send_header('Content-Type', 'text/event-stream'); self.end_headers()
            return
        return FakeHermes.do_GET(self)


class DemandePerdueTests(unittest.TestCase):
    def setUp(self):
        FakeHermes.runs = {}; FakeHermes.keys = {}; FakeHermes.started = 0
        FakeHermes.fail = False; FakeHermes.slow = threading.Event()
        self.fake = http.server.ThreadingHTTPServer(('127.0.0.1', 0), FauxMoteur)
        threading.Thread(target=self.fake.serve_forever, daemon=True).start()
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / 'chat.db'
        self.be = backend_api.ApiBackend(self.db, backend_api.HermesClient('http://127.0.0.1:%d' % self.fake.server_port), 'gpt5')
        self.cartes = []

    def tearDown(self):
        self.fake.shutdown(); self.fake.server_close(); self.tmp.cleanup()

    def creer_carte(self, titre, corps, cle):
        self.cartes.append({'titre': titre, 'corps': corps, 'cle': cle})
        return 't_card%04d' % len(self.cartes)

    # -- outils de rejeu ------------------------------------------------------------------------------------
    def poser_message(self, sub=SUB, texte=LIEN, etat='running', run_id=RUN, created=None, conv=CONV, live=False):
        now = time.time() if created is None else float(created)
        with self.be._db() as c:
            if not c.execute('select 1 from conversations where id=?', (conv,)).fetchone():
                c.execute('update conversations set active=0')
                c.execute('insert into conversations(id,hermes_session,title,created,active) values(?,?,?,?,1)',
                          (conv, SESSION, 'Conversation', now - 60))
            c.execute('insert into messages(conv,role,text,ts,submission) values(?,?,?,?,?)', (conv, 'user', texte, now, sub))
            c.execute('insert into submissions(submission,conv,text,created,state,run_id,origin,live) values(?,?,?,?,?,?,?,?)',
                      (sub, conv, texte, now, etat, run_id, 'mc', int(live)))

    def poser_run(self, run_id, status, output='', texte=LIEN):
        FakeHermes.runs[run_id] = {'input': texte, 'session': SESSION, 'status': status, 'output': output, 'mute': True}

    def attendre(self, sid, sub, t=8):
        end = time.time() + t
        while time.time() < end:
            if self.be.reply(sid, sub)['state'] != 'working':
                return
            time.sleep(0.03)
        self.fail('le tour ne s’est jamais terminé : %s' % self.be.reply(sid, sub))

    def fil(self, sid=CONV):
        return self.be.messages(sid)['messages']

    def notices_perdues(self, sid=CONV):
        return [m for m in self.fil(sid) if m['role'] == 'notice' and m.get('kind') == 'demande_perdue']

    # -- cas réel 3930/3931 -----------------------------------------------------------------------------------
    def test_cas_reel_3930_3931_alerte_et_carte(self):
        """Le lien Reel du 30/12 05:40 dont le tour a rendu « Operation interrupted… » ne disparaît plus."""
        self.poser_message()
        self.poser_run(RUN, 'cancelled', AVIS_3931)
        self.be.lost_card = self.creer_carte
        self.be._enqueue(CONV, ('resume', SUB, RUN))
        self.attendre(CONV, SUB)

        self.assertEqual(self.be.reply(CONV, SUB)['detail'], 'failed')
        msgs = self.fil()
        self.assertEqual([m['role'] for m in msgs], ['user', 'notice', 'assistant'])
        # 1. le fil dit clairement, en français, que la demande n'a pas été traitée (sans jargon)
        reponse = msgs[-1]['text']
        self.assertEqual(reponse, backend_api.LOST_DEMAND_TEXT)
        self.assertIn('pas été traitée', reponse)
        self.assertIn('carte de suivi', reponse)
        self.assertNotIn('Operation interrupted', reponse)
        self.assertNotIn('not processed', reponse)
        # 2. alerte visible + carte de suivi avec le texte d'origine
        notices = self.notices_perdues()
        self.assertEqual(len(notices), 1)
        ref = notices[0]['ref']
        self.assertEqual(ref.get('type'), 'kanban')
        self.assertEqual(ref.get('task'), 't_card0001')
        self.assertEqual(ref.get('state'), 'lost')   # jamais un compte rendu : l'alerte reste dans le fil
        self.assertIn('Demande non traitée', notices[0]['text'])
        self.assertEqual(len(self.cartes), 1)
        carte = self.cartes[0]
        self.assertEqual(carte['cle'], 'mc-demande-perdue-' + SUB)
        self.assertIn('Demande du chat non traitée', carte['titre'])
        self.assertIn('Message d’origine', carte['corps'])
        self.assertIn(LIEN, carte['corps'])
        self.assertIn(CONV, carte['corps'])
        # 3. aucun compte rendu détourné : l'alerte n'apparaît pas dans l'onglet Comptes rendus
        self.assertNotIn('perdue:' + SUB, [k for k in self.be._report_items(light=True)])

    def test_cas_reel_sans_doublon_au_rejeu_et_au_filet(self):
        self.poser_message()
        self.poser_run(RUN, 'cancelled', AVIS_3931)
        self.be.lost_card = self.creer_carte
        self.be._enqueue(CONV, ('resume', SUB, RUN))
        self.attendre(CONV, SUB)
        # rejeu du même message (second veilleur, filet des tours morts plus tard, appel direct)
        self.be._lost_demand(CONV, SUB, (), 'rejeu')
        self.assertEqual(self.be.check_dead_turns(now=time.time() + 24 * 3600), [])
        self.be.check_dead_turns(now=time.time() + 24 * 3600)
        self.assertEqual(len(self.cartes), 1)
        self.assertEqual(len(self.notices_perdues()), 1)
        self.assertEqual([m['role'] for m in self.fil()], ['user', 'notice', 'assistant'])
        # le tour n'est jamais relancé automatiquement à la place de Thibaud
        self.assertEqual(FakeHermes.started, 0)

    def test_avis_gateway_your_request_was_not_processed(self):
        """Texte exact du gateway.log : même traitement que le cas 3931."""
        self.poser_message()
        self.poser_run(RUN, 'cancelled', AVIS_GATEWAY)
        self.be.lost_card = self.creer_carte
        self.be._enqueue(CONV, ('resume', SUB, RUN))
        self.attendre(CONV, SUB)
        self.assertEqual(self.fil()[-1]['text'], backend_api.LOST_DEMAND_TEXT)
        self.assertEqual(len(self.cartes), 1)
        self.assertEqual(len(self.notices_perdues()), 1)

    def test_texte_final_avis_echec_meme_si_statut_completed(self):
        """Un tour « terminé » dont le texte est un avis d'échec reste une demande non traitée."""
        self.poser_message()
        self.poser_run(RUN, 'completed', AVIS_GATEWAY)
        self.be.lost_card = self.creer_carte
        self.be._enqueue(CONV, ('resume', SUB, RUN))
        self.attendre(CONV, SUB)
        self.assertEqual(self.fil()[-1]['text'], backend_api.LOST_DEMAND_TEXT)
        self.assertEqual(len(self.cartes), 1)

    def test_reponse_vide_sans_texte_est_signalee(self):
        self.poser_message()
        self.poser_run(RUN, 'completed', '')
        self.be.lost_card = self.creer_carte
        self.be._enqueue(CONV, ('resume', SUB, RUN))
        self.attendre(CONV, SUB)
        self.assertEqual(self.fil()[-1]['text'], backend_api.LOST_DEMAND_TEXT)
        self.assertEqual(len(self.cartes), 1)

    def test_carte_impossible_alerte_quand_meme(self):
        """Kanban indisponible : pas de carte, mais l'alerte et la phrase française restent dans le fil."""
        self.poser_message()
        self.poser_run(RUN, 'cancelled', AVIS_3931)
        def rate(titre, corps, cle):
            raise RuntimeError('kanban hors service')
        self.be.lost_card = rate
        self.be._enqueue(CONV, ('resume', SUB, RUN))
        self.attendre(CONV, SUB)
        self.assertEqual(self.fil()[-1]['text'], backend_api.LOST_DEMAND_NO_CARD)
        notices = self.notices_perdues()
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0]['ref'].get('type'), 'lost')
        self.assertIn(LIEN, notices[0]['text'])   # le message d'origine reste visible dans le fil

    # -- tour mort (5 min sans réponse) -----------------------------------------------------------------------
    def test_tour_mort_sans_reponse_cree_alerte_et_carte(self):
        self.be.lost_card = self.creer_carte
        self.poser_message(sub='imac-mc-morte0001', etat='queued', run_id=None, created=time.time() - 400)
        fait = self.be.check_dead_turns(now=time.time())
        self.assertEqual(fait, ['imac-mc-morte0001'])
        self.assertEqual(len(self.cartes), 1)
        self.assertEqual(len(self.notices_perdues()), 1)
        roles = [(m['role'], m['text']) for m in self.fil()]
        self.assertIn(('assistant', backend_api.LOST_DEMAND_TEXT), roles)
        self.assertEqual(self.be.check_dead_turns(now=time.time()), [])   # jamais deux fois
        self.assertEqual(len(self.cartes), 1)

    def test_tour_recent_ou_suivi_ou_en_file_nest_pas_mort(self):
        self.be.lost_card = self.creer_carte
        # 1. récent : rien
        self.poser_message(sub='imac-mc-recent001', etat='running', run_id='run_recent', created=time.time() - 30)
        self.assertEqual(self.be.check_dead_turns(now=time.time()), [])
        # 2. suivi dans ce processus : son veilleur conclut, le filet n'y touche pas
        self.poser_message(sub='imac-mc-suivi0001', etat='running', run_id='run_suivi', created=time.time() - 900)
        with self.be._lock:
            self.be._live[CONV] = {'running': True, 'text': '', 'run_id': 'run_suivi', 'sub': 'imac-mc-suivi0001'}
        # 3. en file derrière ce tour vivant : sera traité juste après, pas perdu
        self.poser_message(sub='imac-mc-file00001', etat='queued', run_id=None, created=time.time() - 900)
        self.assertEqual(self.be.check_dead_turns(now=time.time()), [])
        self.assertEqual(len(self.cartes), 0)

    # -- pas de trace pour les tours normaux ni les arrêts demandés -----------------------------------------
    def test_tour_normal_ne_cree_rien(self):
        self.be.lost_card = self.creer_carte
        sid = self.be.active_id()
        self.be.send(sid, 'salut', 'imac-mc-normal001')
        self.attendre(sid, 'imac-mc-normal001')
        self.assertEqual(self.fil(sid)[-1]['text'], 'Bonjour salut')
        self.assertEqual(self.cartes, [])
        self.assertEqual([m for m in self.fil(sid) if m['role'] == 'notice'], [])

    def test_arret_demande_par_thibaud_ne_cree_pas_de_carte(self):
        """« Tour interrompu. » (barge-in ou /stop) : arrêt voulu, aucune carte, aucun avis d'échec."""
        self.be.lost_card = self.creer_carte
        sub = 'imac-mc-stop000001'
        self.poser_message(sub=sub, etat='running', run_id='run_stop1')
        self.poser_run('run_stop1', 'running', '')
        self.be._enqueue(CONV, ('resume', sub, 'run_stop1'))
        end = time.time() + 5
        while time.time() < end and not (self.be._live.get(CONV) or {}).get('run_id'):
            time.sleep(0.03)
        self.assertTrue(self.be.command(CONV, '/stop')['ok'])
        self.attendre(CONV, sub)
        self.assertEqual(self.fil(CONV)[-1]['text'], 'Tour interrompu.')
        self.assertEqual(self.cartes, [])
        self.assertEqual([m for m in self.fil(CONV) if m['role'] == 'notice'], [])

    def test_notices_cron_comptes_rendus_et_a_toi_ne_sont_jamais_touchees(self):
        sid = self.be.active_id()
        with self.be._db() as c:
            c.execute("insert into messages(conv,role,text,ts,source,kind,ref,seen) values(?,?,?,?,?,?,?,0)",
                      (sid, 'notice', '**✅ Carte terminée** · test', time.time() - 900, 'kanban:gona:1', 'kanban',
                       json.dumps({'type': 'kanban', 'board': 'gona', 'task': 't_aaaaaaaa', 'state': 'done'})))
            c.execute("insert into messages(conv,role,text,ts,source,kind,ref,seen) values(?,?,?,?,?,?,?,0)",
                      (sid, 'notice', '**⏳ Décision dans À toi** · test', time.time() - 900, 'kanban:gona:2', 'kanban',
                       json.dumps({'type': 'kanban', 'board': 'gona', 'task': 't_bbbbbbbb', 'state': 'waiting'})))
            c.execute("insert into messages(conv,role,text,ts,source,kind,ref,seen) values(?,?,?,?,?,?,?,0)",
                      (sid, 'notice', 'Brief du matin', time.time() - 900, 'cron:brief', 'cron', '{}'))
        self.be.lost_card = self.creer_carte
        self.assertEqual(self.be.check_dead_turns(now=time.time() + 3600), [])
        self.assertEqual(self.cartes, [])
        self.assertEqual(self.notices_perdues(sid), [])

    # -- rattrapage du cas réel déjà conclu (base réelle : messages 3930/3931) ----------------------------------
    def test_rattrapage_du_cas_reel_3930_3931_sur_base_rejouee(self):
        """Base réelle avant le filet : message 3930, réponse anglaise 3931, état cancelled → rattrapage visible."""
        c = sqlite3.connect(self.db); c.row_factory = sqlite3.Row
        c.execute('update conversations set active=0')
        c.execute("insert or ignore into conversations(id,hermes_session,title,created,active) values(?,?,?,?,0)",
                  (CONV, SESSION, 'Conversation', 1798616319.0 - 100))
        c.execute("insert into conversations(id,hermes_session,title,created,active) values(?,?,?,?,1)",
                  ('20261230_093500_8c997811', 'mc-aaff980cebfd44e08add7753', 'Conversation', 1798619700.0))
        c.execute("insert into messages(conv,role,text,ts,submission) values(?,?,?,?,?)",
                  (CONV, 'user', LIEN, 1798616319.33, SUB))
        c.execute("insert into messages(conv,role,text,ts,submission) values(?,?,?,?,?)",
                  (CONV, 'assistant', AVIS_3931, 1798616339.09, SUB))
        c.execute("insert into submissions(submission,conv,text,created,state,run_id,origin,live) values(?,?,?,?,?,?,?,0)",
                  (SUB, CONV, LIEN, 1798616319.33, 'cancelled', RUN, 'mc'))
        c.commit(); c.close()

        res = backend_api.repair_lost_demand(self.db, SUB, alert_conv='20261230_093500_8c997811', card=self.creer_carte)
        self.assertTrue(res['ajoute'])
        self.assertEqual(res['carte'], 't_card0001')
        # le vieux message anglais est remplacé par la phrase française
        self.assertEqual(self.fil(CONV)[-1]['text'], backend_api.LOST_DEMAND_TEXT)
        # l'alerte est visible dans la conversation active, avec la carte à ouvrir
        actives = self.fil('20261230_093500_8c997811')
        self.assertEqual([m['role'] for m in actives], ['notice'])
        self.assertEqual(actives[0]['ref']['task'], 't_card0001')
        self.assertIn(LIEN, actives[0]['text'])
        self.assertEqual(len(self.cartes), 1)
        self.assertIn(LIEN, self.cartes[0]['corps'])
        # jamais deux fois
        res2 = backend_api.repair_lost_demand(self.db, SUB, alert_conv='20261230_093500_8c997811', card=self.creer_carte)
        self.assertFalse(res2['ajoute'])
        self.assertEqual(len(self.cartes), 1)
        self.assertEqual(len(self.fil('20261230_093500_8c997811')), 1)

    def test_avis_reel_reconnu_sans_toucher_un_arret_voulu(self):
        self.assertTrue(backend_api.is_lost_demand_notice(AVIS_3931))
        self.assertTrue(backend_api.is_lost_demand_notice(AVIS_GATEWAY))
        self.assertTrue(backend_api.is_lost_demand_notice('⚠️ ' + AVIS_GATEWAY))
        self.assertFalse(backend_api.is_lost_demand_notice(
            '⚠️ Your message was interrupted before processing started (likely by a recent /stop). Please send it again.'))
        self.assertFalse(backend_api.is_lost_demand_notice('Tour interrompu.'))
        self.assertFalse(backend_api.is_lost_demand_notice('Bonjour, voici la réponse.'))
        self.assertFalse(backend_api.is_lost_demand_notice(''))


if __name__ == '__main__':
    unittest.main()
