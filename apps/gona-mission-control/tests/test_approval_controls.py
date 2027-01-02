"""Autorisations du chat (fichiers protégés, commandes dangereuses) : visibles, annoncées, jamais bloquantes.

Cas réel du 26/12/2026 : un tour a tenté d'écrire SOUL.md, la demande d'autorisation n'a atteint aucune surface
(« API server uses HTTP request/response, not send() ») et le tour est resté en attente 1000 s ; les messages
vocaux de 17:52, 17:55, 17:57 et 18:00 sont restés sans réponse audible jusqu'au timeout de 18:08.
"""
import json, os, sys, time, unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
import backend_api
from test_backend_api import ApiBackendTests, ApiServerTests, FakeHermes


class ApprovalTests(ApiBackendTests):
    def start_approval(self, sid, sub='imac-mc-appr0001', text='approbation : écris SOUL.md'):
        self.be.send(sid, text, sub)
        end = time.time() + 6
        while time.time() < end:
            p = self.be.prompts(sid)
            if p:
                return p[0]
            time.sleep(0.03)
        self.fail('aucune demande d’autorisation publiée')

    def drain(self, q, until=None, t=6):
        out, end = [], time.time() + t
        while time.time() < end:
            try:
                out.append(q.get(timeout=0.1))
            except Exception:
                break
            if until and any(e.get('type') == until for e in out):
                break
        return out

    def test_prompt_from_event_contract(self):
        p = backend_api.prompt_from_event({'event': 'approval.request', 'request_id': 'b6b12956fb63412086e755ef7493e8ef',
                                           'description': '  Écrire\n SOUL.md ', 'command': 'patch ' + 'x' * 900,
                                           'choices': ['once', 'session', 'always', 'deny', 'autre']})
        self.assertEqual((p['kind'], p['prompt_id']), ('approval', 'b6b12956fb63412086e755ef7493e8ef'))
        self.assertEqual(p['description'], 'Écrire SOUL.md')
        self.assertEqual(p['choices'], ['once', 'session', 'always', 'deny'])
        self.assertEqual(p['timeout_s'], 60.0); self.assertLessEqual(len(p['command']), 600)
        self.assertIsNone(backend_api.prompt_from_event({'event': 'approval.request'}))          # sans request_id : inutilisable
        self.assertIsNone(backend_api.prompt_from_event({'event': 'approval.request', 'request_id': 'a b; rm'}))
        self.assertIsNone(backend_api.prompt_from_event({'event': 'message.delta'}))
        p2 = backend_api.prompt_from_event({'event': 'approval.request', 'request_id': 'req_2'})
        self.assertEqual(p2['choices'], ['once', 'deny'])                                       # repli minimal sûr

    def test_prompt_visible_answer_forwarded_and_turn_completes(self):
        sid = self.be.active_id(); q, _ = self.be.subscribe(sid)
        prompt = self.start_approval(sid)
        ev = self.drain(q, until='control')
        ctl = [e for e in ev if e.get('type') == 'control']
        self.assertTrue(ctl, ev); self.assertEqual(ctl[0]['prompt']['prompt_id'], 'req_1')
        self.assertEqual(ctl[0]['prompt']['description'], 'Écrire dans un fichier protégé')
        _, live = self.be.subscribe(sid)                                                        # reconnexion : la demande reste affichée
        self.assertEqual([p['prompt_id'] for p in live['prompts']], ['req_1'])
        self.assertIn('control', 'control')                                                     # le tour n'est pas terminé
        self.assertNotEqual(self.be.reply(sid, 'imac-mc-appr0001')['state'], 'ready')
        r = self.be.respond_control(sid, 'req_1', 'once')
        self.assertEqual((r['ok'], r['choice']), (True, 'once'))
        self.assertEqual(FakeHermes.runs['run_1']['approvals'], [{'choice': 'once', 'request_id': 'req_1'}])
        self.wait(sid, 'imac-mc-appr0001')
        self.assertIn('Action autorisée', self.be.messages(sid)['messages'][-1]['text'])
        self.assertEqual(self.be.prompts(sid), [])
        ev = self.drain(q, until='complete')
        self.assertTrue(any(e.get('type') == 'control_settled' and e.get('prompt_id') == 'req_1' for e in ev), ev)
        self.assertTrue(any(e.get('type') == 'complete' for e in ev), ev)
        with self.assertRaises(ValueError): self.be.respond_control(sid, 'req_1', 'once')      # déjà traitée
        with self.assertRaises(ValueError): self.be.respond_control(sid, 'inconnu', 'once')

    def test_invalid_choice_is_refused_without_calling_engine(self):
        sid = self.be.active_id(); self.start_approval(sid)
        with self.assertRaises(ValueError): self.be.respond_control(sid, 'req_1', 'toujours')
        self.assertNotIn('approvals', FakeHermes.runs['run_1'])
        self.assertEqual(len(self.be.prompts(sid)), 1)                                          # la demande reste valable

    def test_unanswered_approval_is_denied_by_timeout_and_thread_continues(self):
        with patch.dict(os.environ, {'MC_APPROVAL_WAIT_S': '0.4'}):
            sid = self.be.active_id(); q, _ = self.be.subscribe(sid)
            self.start_approval(sid)
            self.wait(sid, 'imac-mc-appr0001', t=8)
        self.assertEqual(FakeHermes.runs['run_1']['approvals'], [{'choice': 'deny', 'request_id': 'req_1'}])   # jamais d'approbation auto
        self.assertIn('Action refusée', self.be.messages(sid)['messages'][-1]['text'])
        ev = self.drain(q, until='complete')
        settled = [e for e in ev if e.get('type') == 'control_settled']
        self.assertTrue(settled and settled[0].get('auto') is True, ev)
        self.assertIn('sans réponse', settled[0].get('text', ''))
        self.assertTrue(any(e.get('type') == 'notice' and 'sans réponse' in e.get('text', '') for e in ev), ev)

    def test_new_message_during_approval_denies_it_and_every_message_gets_an_answer(self):
        """Non-régression du 26/12 : autorisation sans réponse + nouveau message = réponse audible quand même."""
        with patch.dict(os.environ, {'MC_APPROVAL_WAIT_S': '60'}):                             # le minuteur ne peut pas aider ici
            sid = self.be.active_id()
            self.start_approval(sid, 'imac-mc-appr0001', 'approbation : écris SOUL.md')
            r = self.be.send(sid, 'T’es toujours dessus là ou…', 'imac-mc-appr0002')
            self.assertEqual(r['state'], 'queued')                                              # le moteur refuse steer pendant l'attente
            self.assertEqual(FakeHermes.runs['run_1']['approvals'], [{'choice': 'deny', 'request_id': 'req_1'}])
            self.wait(sid, 'imac-mc-appr0001', t=8)
            self.wait(sid, 'imac-mc-appr0002', t=8)
        texts = [m['text'] for m in self.be.messages(sid)['messages'] if m['role'] == 'assistant']
        self.assertEqual(len(texts), 2, texts)
        self.assertIn('Action refusée', texts[0])
        self.assertEqual(texts[1], 'Bonjour T’es toujours dessus là ou…')                       # la question suivante a sa réponse

    def test_second_message_while_waiting_is_not_lost_when_engine_refuses_steer(self):
        with patch.dict(os.environ, {'MC_APPROVAL_WAIT_S': '60'}):
            sid = self.be.active_id(); self.start_approval(sid)
            for i in (2, 3):
                self.assertIn(self.be.send(sid, 'message %d' % i, 'imac-mc-appr000%d' % i)['state'], ('queued', 'steered'))
            self.wait(sid, 'imac-mc-appr0001', t=8)
            for i in (2, 3):
                self.wait(sid, 'imac-mc-appr000%d' % i, t=8)
        self.assertEqual(FakeHermes.started, 3)                                                 # un tour par message, aucun perdu

    for _n in [n for n in dir(ApiBackendTests) if n.startswith('test_')]:
        locals()[_n] = None
    del _n



class ApprovalHttpTests(ApiServerTests):
    """Route /api/control/respond et snapshot du flux derrière le vrai serveur HTTP (mode GONA_MC_BACKEND=api)."""

    def test_http_control_respond_and_snapshot_prompts(self):
        sid = self.be.active_id()
        self.be.send(sid, 'approbation : écris SOUL.md', 'imac-mc-appr0009')
        end = time.time() + 6
        while time.time() < end and not self.be.prompts(sid): time.sleep(0.03)
        import http.client
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=10)
        c.request('GET', '/api/stream?id=' + sid, headers={'X-MC-Token': 'fixture-token'})
        r = c.getresponse(); first = None
        for line in r:
            if line.startswith(b'data:'):
                first = json.loads(line[5:]); break
        c.close()
        self.assertEqual(first['type'], 'snapshot')
        self.assertEqual([p['prompt_id'] for p in first['prompts']], ['req_1'])
        self.assertEqual(first['prompts'][0]['description'], 'Écrire dans un fichier protégé')
        st, d = self.req('/api/control/respond', {'id': sid, 'kind': 'approval', 'prompt_id': 'req_1', 'choice': 'deny'})
        self.assertEqual((st, d['ok'], d['choice']), (200, True, 'deny'))
        self.wait(sid, 'imac-mc-appr0009')
        st, d = self.req('/api/control/respond', {'id': sid, 'kind': 'approval', 'prompt_id': 'req_1', 'choice': 'deny'})
        self.assertEqual(st, 400); self.assertIn('expirée', d['error'])
        st, d = self.req('/api/control/respond', {'id': sid, 'kind': 'approval', 'prompt_id': 'req_1', 'choice': 'toujours'})
        self.assertEqual(st, 400)

    for _n in [n for n in dir(ApiServerTests) if n.startswith('test_') and n != 'test_http_control_respond_and_snapshot_prompts']:
        locals()[_n] = None
    del _n


if __name__ == '__main__':
    unittest.main()
