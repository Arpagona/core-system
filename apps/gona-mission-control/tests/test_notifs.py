"""Pastilles et lecture synchronisée : état de lecture par utilisateur, repère initial, fenêtre, actions à traiter, flux SSE."""
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import notifs
import server

NOW = 1_800_000_000.0
DAY = 86400


class Horloge:
    def __init__(self, t=NOW):
        self.t = t

    def __call__(self):
        return self.t


def rapports(*spec):
    """spec : (clé, âge en heures, tâche)."""
    return [{'key': k, 'ts': NOW - h * 3600, 'task': t, 'empty': False} for k, h, t in spec]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clock = Horloge()
        self.index = rapports(('cron:a', 5, None), ('kanban:gona:2', 3, 't_00000002'), ('kanban:gona:3', 1, 't_00000003'))
        self.sources = {'pdca': lambda: 2, 'tasks': lambda: 1, 'relances': lambda: 0}
        self.n = notifs.Notifs(Path(self.tmp.name) / 'lectures.db', lambda: list(self.index), self.sources, clock=self.clock)

    def tearDown(self):
        self.tmp.cleanup()


class Lecture(Base):
    def test_premier_appareil_sans_repere_ne_cree_pas_d_historique_non_lu(self):
        self.n.seed('owner', 0)
        s = self.n.snapshot('owner')
        self.assertEqual(s['unread'], [])
        self.assertNotIn('reports', s['rub'])

    def test_ancien_repere_local_est_respecte(self):
        self.n.seed('owner', NOW - 4 * 3600)       # tout ce qui est plus ancien que 4 h était vu sur cet appareil
        s = self.n.snapshot('owner')
        self.assertEqual(s['unread'], ['kanban:gona:3', 'kanban:gona:2'])
        self.assertEqual(s['rub']['reports'], {'unread': 2})

    def test_repere_provisoire_peut_etre_abaisse_une_fois_par_un_vrai_repere(self):
        self.n.seed('owner', 0)                      # appareil neuf
        self.assertEqual(self.n.snapshot('owner')['unread'], [])
        self.n.seed('owner', NOW - 4 * 3600)         # un autre appareil apporte ses vraies lectures
        self.assertEqual(len(self.n.snapshot('owner')['unread']), 2)
        self.n.seed('owner', NOW - 10 * 3600)        # ensuite le repère ne bouge plus vers le bas
        self.assertEqual(len(self.n.snapshot('owner')['unread']), 2)

    def test_repere_ne_fait_que_monter(self):
        self.n.seed('owner', NOW - 4 * 3600)
        self.n.seed('owner', NOW - 2 * 3600)
        self.assertEqual(self.n.snapshot('owner')['unread'], ['kanban:gona:3'])

    def test_lecture_d_un_rapport_garde_les_autres(self):
        self.n.seed('owner', NOW - 10 * 3600)
        self.assertEqual(self.n.snapshot('owner')['rub']['reports']['unread'], 3)
        self.assertEqual(self.n.mark_read('owner', keys=['kanban:gona:2']), 1)
        s = self.n.snapshot('owner')
        self.assertEqual(sorted(s['unread']), ['cron:a', 'kanban:gona:3'])
        self.assertEqual(s['rub']['reports']['unread'], 2)

    def test_dernier_non_lu_fait_disparaitre_la_pastille(self):
        self.n.seed('owner', NOW - 2 * 3600)
        self.assertEqual(self.n.snapshot('owner')['unread'], ['kanban:gona:3'])
        self.n.mark_read('owner', keys=['kanban:gona:3'])
        s = self.n.snapshot('owner')
        self.assertNotIn('reports', s['rub'])
        self.assertEqual(s['unread'], [])

    def test_lecture_idempotente_et_cles_inconnues_ignorees(self):
        self.n.seed('owner', NOW - 10 * 3600)
        self.assertEqual(self.n.mark_read('owner', keys=['cron:a', 'cron:a', 'inconnu']), 1)
        self.assertEqual(self.n.mark_read('owner', keys=['cron:a']), 0)

    def test_lecture_par_carte(self):
        self.n.seed('owner', NOW - 10 * 3600)
        self.n.mark_read('owner', task='t_00000003')
        self.assertNotIn('kanban:gona:3', self.n.snapshot('owner')['unread'])
        self.assertEqual(self.n.mark_read('owner', task='t_inconnue'), 0)

    def test_tout_marquer_lu(self):
        self.n.seed('owner', NOW - 10 * 3600)
        self.n.mark_read('owner', everything=True)
        self.assertEqual(self.n.snapshot('owner')['unread'], [])

    def test_rev_monte_a_chaque_changement_utile(self):
        self.n.seed('owner', NOW - 10 * 3600)
        r0 = self.n.snapshot('owner')['rev']
        self.n.mark_read('owner', keys=['cron:a'])
        r1 = self.n.snapshot('owner')['rev']
        self.n.mark_read('owner', keys=['cron:a'])
        self.assertGreater(r1, r0)
        self.assertEqual(self.n.snapshot('owner')['rev'], r1)

    def test_utilisateurs_independants(self):
        self.n.seed('owner', NOW - 10 * 3600); self.n.seed('u:laura', NOW - 10 * 3600)
        self.n.mark_read('owner', keys=['cron:a'])
        self.assertEqual(len(self.n.snapshot('u:laura')['unread']), 3)
        self.assertEqual(len(self.n.snapshot('owner')['unread']), 2)

    def test_fenetre_21_jours_et_rapports_vides(self):
        self.index += [{'key': 'vieux', 'ts': NOW - 30 * DAY, 'task': None, 'empty': False},
                       {'key': 'vide', 'ts': NOW - 3600, 'task': None, 'empty': True}]
        self.n.seed('owner', NOW - 60 * DAY)
        self.assertEqual(sorted(self.n.snapshot('owner')['unread']), ['cron:a', 'kanban:gona:2', 'kanban:gona:3'])

    def test_persistance_apres_redemarrage(self):
        self.n.seed('owner', NOW - 10 * 3600)
        self.n.mark_read('owner', keys=['cron:a', 'kanban:gona:2'])
        n2 = notifs.Notifs(Path(self.tmp.name) / 'lectures.db', lambda: list(self.index), self.sources, clock=self.clock)
        self.assertEqual(n2.snapshot('owner')['unread'], ['kanban:gona:3'])

    def test_nouveau_rapport_arrive_non_lu(self):
        self.n.seed('owner', NOW - 10 * 3600); self.n.mark_read('owner', everything=True)
        self.clock.t += 60; self.n.invalidate()
        self.index.append({'key': 'cron:b', 'ts': self.clock.t - 5, 'task': None, 'empty': False})
        self.assertEqual(self.n.snapshot('owner')['unread'], ['cron:b'])

    def test_entrees_invalides(self):
        for kw in ({'keys': 'x'}, {'keys': [1]}, {'keys': ['a'] * 300}, {'task': 5}):
            with self.assertRaises(ValueError, msg=kw):
                self.n.mark_read('owner', **kw)
        with self.assertRaises(ValueError):
            self.n.snapshot('')


class AATraiter(Base):
    def test_actions_comptees_une_fois_et_sans_zero(self):
        s = self.n.snapshot('owner')
        self.assertEqual(s['rub'], {'pdca': {'action': 2}, 'tasks': {'action': 1}})
        self.assertEqual(s['total'], {'action': 3, 'unread': 0, 'n': 3})

    def test_action_et_non_lu_restent_distincts(self):
        self.n.seed('owner', NOW - 2 * 3600)
        s = self.n.snapshot('owner')
        self.assertEqual(s['total'], {'action': 3, 'unread': 1, 'n': 4})
        self.assertEqual(s['rub']['reports'], {'unread': 1})

    def test_action_reste_tant_que_non_resolue_meme_apres_lecture(self):
        self.n.mark_read('owner', everything=True)
        self.assertEqual(self.n.snapshot('owner')['rub']['pdca'], {'action': 2})
        self.n.sources['pdca'] = lambda: 0
        self.n.invalidate()
        self.assertNotIn('pdca', self.n.snapshot('owner')['rub'])

    def test_source_en_panne_garde_la_derniere_valeur(self):
        self.n.snapshot('owner')
        def casse():
            raise RuntimeError('boum')
        self.n.sources['pdca'] = casse
        self.clock.t += notifs.SOURCE_TTL + 1
        self.assertEqual(self.n.snapshot('owner')['rub']['pdca'], {'action': 2})

    def test_vues_filtrees_pour_un_autre_compte(self):
        s = self.n.snapshot('u:laura', views={'tasks', 'reports', 'relances'})
        self.assertEqual(s['rub'], {'tasks': {'action': 1}})


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.index = [{'key': 'cron:a', 'ts': time.time() - 7200, 'task': None, 'empty': False},
                     {'key': 'kanban:gona:2', 'ts': time.time() - 3600, 'task': 't_00000002', 'empty': False},
                     {'key': 'kanban:gona:3', 'ts': time.time() - 60, 'task': 't_00000003', 'empty': False}]
        cls.n = notifs.Notifs(Path(cls.tmp.name) / 'l.db', lambda: list(cls.index), {'pdca': lambda: 2, 'tasks': lambda: 1, 'compta': lambda: 4})
        cls.patch = patch.object(server, 'NOTIFS', cls.n)
        cls.patch.start()
        cls.srv = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.srv.daemon_threads = True
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close(); cls.patch.stop(); cls.tmp.cleanup()

    def headers(self, mode):
        h = {'X-Gona': '1', 'Content-Type': 'application/json'}
        if mode == 'navigateur':
            h['Cookie'] = 'gona_mc=' + server.COOKIE
        elif mode == 'agent':
            h['X-MC-Token'] = 'fixture-token'
        return h

    def call(self, method, path, body=None, mode='navigateur', who=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        ctx = patch.object(server.Handler, 'memoire_login', lambda s: who) if who else patch.object(server.Handler, 'authorized', server.Handler.authorized)
        with ctx, patch.object(server.Handler, 'authorized', (lambda s: True) if who else server.Handler.authorized):
            c.request(method, path, json.dumps(body) if body is not None else None, self.headers(mode))
            r = c.getresponse(); data = r.read()
        c.close()
        try:
            return r.status, json.loads(data)
        except ValueError:
            return r.status, data

    def test_anonyme_refuse(self):
        self.assertEqual(self.call('GET', '/api/notifs', mode='anonyme')[0], 401)
        self.assertEqual(self.call('POST', '/api/notifs/read', {'keys': ['cron:a']}, mode='anonyme')[0], 401)

    def test_deux_sessions_du_proprietaire_partagent_la_lecture(self):
        st, a = self.call('POST', '/api/notifs/seed', {'seen': time.time() - 10 * 3600})
        self.assertEqual(st, 200); self.assertEqual(a['rub']['reports'], {'unread': 3})
        self.assertEqual(a['rub']['pdca'], {'action': 2}); self.assertEqual(a['rub']['compta'], {'action': 4})
        st, b = self.call('POST', '/api/notifs/read', {'keys': ['kanban:gona:2'], 'device': 'android'})
        self.assertEqual(b['rub']['reports'], {'unread': 2})
        st, vu = self.call('GET', '/api/notifs')            # autre appareil, autre connexion
        self.assertEqual(sorted(vu['unread']), ['cron:a', 'kanban:gona:3'])
        self.call('POST', '/api/notifs/read', {'task': 't_00000003', 'device': 'ryzen'})
        self.assertEqual(self.call('GET', '/api/notifs')[1]['unread'], ['cron:a'])
        self.call('POST', '/api/notifs/read', {'keys': ['cron:a']})
        st, fin = self.call('GET', '/api/notifs')
        self.assertNotIn('reports', fin['rub']); self.assertEqual(fin['unread'], [])

    def test_agent_ne_marque_rien(self):
        self.assertEqual(self.call('POST', '/api/notifs/read', {'keys': ['cron:a']}, mode='agent')[0], 403)

    def test_autre_compte_a_son_propre_etat_sans_espaces_prives(self):
        self.call('POST', '/api/notifs/seed', {'seen': time.time() - 10 * 3600}, who='laura')
        st, s = self.call('GET', '/api/notifs', who='laura')
        self.assertEqual(st, 200)
        self.assertNotIn('pdca', s['rub']); self.assertNotIn('compta', s['rub'])
        self.assertEqual(s['rub']['tasks'], {'action': 1})

    def test_requete_invalide(self):
        self.assertEqual(self.call('POST', '/api/notifs/read', {'keys': 'x'})[0], 400)

    def test_flux_sse_pousse_la_lecture_faite_ailleurs(self):
        self.call('POST', '/api/notifs/seed', {'seen': time.time() - 10 * 3600})
        self.index.append({'key': 'cron:sse-%d' % time.time(), 'ts': time.time(), 'task': None, 'empty': False}); self.n.invalidate()
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=15)
        c.request('GET', '/api/notifs/stream', headers=self.headers('navigateur'))
        r = c.getresponse()
        self.assertEqual(r.status, 200); self.assertIn('text/event-stream', r.getheader('Content-Type') or '')

        def evenement():
            while True:
                ligne = r.fp.readline().decode()
                if ligne.startswith('data: '):
                    return json.loads(ligne[6:])
        premier = evenement()
        avant = len(premier['unread'])
        self.assertGreaterEqual(avant, 1)
        cible = premier['unread'][0]
        t0 = time.time()
        self.call('POST', '/api/notifs/read', {'keys': [cible], 'device': 'autre'})
        suivant = evenement()
        self.assertNotIn(cible, suivant['unread']); self.assertEqual(len(suivant['unread']), avant - 1)
        self.assertLess(time.time() - t0, 3)      # poussé, pas attendu à la prochaine interrogation
        c.close()

    def test_empreinte_de_l_interface_couvre_notifs_js(self):
        self.assertEqual(self.call('GET', '/notifs.js', mode='anonyme')[0], 200)
        src = Path(server.__file__).read_text(encoding='utf-8')
        self.assertEqual(src.count("'notifs.js'"), 1)


if __name__ == '__main__':
    unittest.main()
