"""Alertes Android : trois catégories filtrées, identifiants stables, pas d'historique au départ, exclusions, secrets masqués, route HTTP."""
import http.client
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import alerts
import backend_api
import server

NOW = 1_800_000_000.0


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / 'chat.db')
        backend_api.ApiBackend(self.db, None)   # schéma réel (messages, submissions, colonnes ajoutées)
        self.items = {}
        self.unread = []
        self.qcm = []
        self.gest = {}
        self.asks = []
        self.t = NOW
        self.a = alerts.Alerts(self.db, lambda: self.items, lambda u: list(self.unread), lambda: self.qcm,
                               lambda: self.gest, lambda: self.asks, clock=lambda: self.t)
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("insert into conversations(id,hermes_session,title,created,active) values('c1','s','t',?,1)", (NOW - 9999,))
            c.commit()

    def tearDown(self):
        self.tmp.cleanup()

    def msg(self, role, text, ts, sub=None, origin='mc', live=0, state='done', source=None):
        with closing(sqlite3.connect(self.db)) as c:
            if sub:
                c.execute('insert or replace into submissions(submission,conv,text,created,state,origin,live) values(?,?,?,?,?,?,?)',
                          (sub, 'c1', 'q', ts - 1, state, origin, live))
            cur = c.execute('insert into messages(conv,role,text,ts,submission,source) values(?,?,?,?,?,?)', ('c1', role, text, ts, sub, source))
            c.commit()
            return cur.lastrowid


class Comptes(Base):
    def test_non_lus_seulement_avec_cible_et_id_stable(self):
        self.items = {'kanban:gona:t_aaaaaaaa': {'key': 'kanban:gona:t_aaaaaaaa', 'ts': NOW - 60, 'text': 'x', 'title': 'Matchers — contrat', 'task': 't_aaaaaaaa', 'state': 'done', 'ref': {}},
                      'cron:z': {'key': 'cron:z', 'ts': NOW - 30, 'text': 'x', 'source': 'Brief du matin', 'state': 'ok', 'ref': {}},
                      'vide': {'key': 'vide', 'ts': NOW, 'text': '(contenu non conservé)', 'empty': True, 'ref': {}},
                      'rec': {'key': 'rec', 'ts': NOW, 'text': 'x', 'title': 'Recette', 'ref': {'recette': True}}}
        self.unread = ['kanban:gona:t_aaaaaaaa', 'cron:z', 'vide', 'rec', 'inconnu']
        r = self.a.reports('owner')
        self.assertEqual([i['id'] for i in r], ['report:cron:z', 'report:kanban:gona:t_aaaaaaaa'])
        self.assertEqual(r[1]['target'], {'view': 'reports', 'key': 'kanban:gona:t_aaaaaaaa', 'task': 't_aaaaaaaa', 'board': None})
        self.assertIsNone(r[0]['target']['task'])
        self.assertEqual(self.a.reports('owner'), r)   # stable d'un appel à l'autre

    def test_lu_ailleurs_disparait(self):
        self.items = {'k': {'key': 'k', 'ts': NOW, 'text': 'x', 'title': 'T', 'ref': {}}}
        self.unread = ['k']
        self.assertEqual(len(self.a.reports('owner')), 1)
        self.unread = []
        self.assertEqual(self.a.reports('owner'), [])

    def test_echec_signale_et_titre_nettoye(self):
        self.items = {'k': {'key': 'k', 'ts': NOW, 'text': 'x', 'title': 'Clé sk-abcdefghijklmnopqrstuv https://x.y/z?t=1', 'state': 'failed', 'ref': {}}}
        self.unread = ['k']
        t = self.a.reports('owner')[0]['title']
        self.assertTrue(t.startswith('Échec · '))
        self.assertNotIn('sk-abc', t)
        self.assertNotIn('https', t)


class ATraiter(Base):
    def test_quatre_sources_ids_stables(self):
        self.qcm = [{'set': 'lot1', 'id': 'q1', 'titre': 'Devis Volomax'}, {'set': 'lot1', 'id': 'q2', 'titre': 'Devis Volomax'}]
        self.gest = {'groupes': [{'gestes': [{'id': 't_11111111', 'geste': 'Appeler le notaire', 'duree': '10 min'}]}],
                     'decisions': [{'id': 't_22222222', 'titre': 'Valider le tarif', 'quoi': 'Choisir A ou B'}]}
        self.asks = [('3', 'Publier la fiche ?')]
        r, incomplet = self.a.atoi()
        self.assertFalse(incomplet)
        ids = sorted(i['id'] for i in r)
        self.assertEqual(ids[0], 'atoi:ask:3:' + alerts._h('Publier la fiche ?'))
        self.assertIn('atoi:qcm:lot1', ids)
        self.assertIn('atoi:geste:t_11111111', ids)
        self.assertIn('atoi:dec:t_22222222', ids)
        qcm = next(i for i in r if i['id'] == 'atoi:qcm:lot1')
        self.assertEqual(qcm['text'], '2 questions à compléter')   # un lot = une alerte, pas une par question
        self.assertEqual(sorted(i['id'] for i in self.a.atoi()[0]), ids)

    def test_rien_en_attente(self):
        self.assertEqual(self.a.atoi(), ([], False))


class Messages(Base):
    def test_sans_since_pas_d_historique(self):
        self.msg('assistant', 'Ancien', NOW - 3600, 's0')
        r1 = self.msg('assistant', 'Tout juste là', NOW - 10, 's1')
        self.assertEqual([i['id'] for i in self.a.messages(None)], ['gona:%d' % r1])   # fenêtre de recouvrement seulement

    def test_reponse_finale_seule(self):
        self.msg('user', 'salut', NOW - 50, 's0')
        ok = self.msg('assistant', 'Voici le résultat **final**. Voir https://exemple.fr/x', NOW - 40, 's1')
        self.msg('assistant', 'Direct', NOW - 39, 's2', live=1)
        self.msg('assistant', 'Écho Live', NOW - 38, None, source='rt:k:a')
        self.msg('assistant', 'Sur Telegram', NOW - 37, 's3', origin='tg')
        self.msg('assistant', 'Le tour a échoué ; renvoie le message.', NOW - 36, 's4', state='failed')
        self.msg('assistant', '[SILENT]', NOW - 35, 's5')
        self.msg('assistant', 'Partiel', NOW - 34, 's6', state='running')
        self.msg('assistant', '   ', NOW - 33, 's7')
        self.msg('notice', 'Carte attend', NOW - 32)
        r = self.a.messages(NOW - 100)
        self.assertEqual([i['id'] for i in r], ['gona:%d' % ok])
        self.assertEqual(r[0]['text'], 'Voici le résultat final. Voir (lien)')
        self.assertEqual(r[0]['target'], {'view': 'chat'})

    def test_ancien_schema_sans_colonne_live_ni_origin(self):
        """Base d'un serveur plus ancien : pas de `live` (ni `origin`) dans submissions ; ne doit pas casser la catégorie GONA."""
        db = str(Path(self.tmp.name) / 'ancien.db')
        with closing(sqlite3.connect(db)) as c:
            c.executescript("create table submissions(submission text primary key, conv text, text text, created real, state text default 'queued', run_id text);"
                            "create table messages(id integer primary key autoincrement, conv text, role text, text text, ts real, submission text, source text);")
            c.execute("insert into submissions(submission,conv,text,created,state) values('s1','c1','q',?, 'done')", (NOW - 41,))
            c.execute("insert into messages(conv,role,text,ts,submission,source) values('c1','assistant','Réponse ancienne base',?, 's1', NULL)", (NOW - 40,))
            c.execute("insert into messages(conv,role,text,ts,submission,source) values('c1','assistant','Écho',?, NULL, 'rt:k:a')", (NOW - 39,))
            c.commit()
        a = alerts.Alerts(db, lambda: {}, lambda u: [], lambda: [], lambda: {}, lambda: [], clock=lambda: NOW)
        self.assertEqual([i['text'] for i in a.messages(NOW - 100)], ['Réponse ancienne base'])

    def test_fenetre_et_recouvrement(self):
        self.msg('assistant', 'Trop vieux', NOW - 7 * 3600, 's1')
        r2 = self.msg('assistant', 'Récent', NOW - 20, 's2')
        self.assertEqual([i['id'] for i in self.a.messages(NOW - 7 * 3600)], ['gona:%d' % r2])
        self.assertEqual([i['id'] for i in self.a.messages(NOW - 10)], ['gona:%d' % r2])   # recouvrement 30 s, le téléphone dédoublonne

    def test_secrets_masques(self):
        i = self.msg('assistant', 'Mot de passe: hunter2hunter2 et clé ghp_abcdefghijklmnop1234 ok', NOW - 5, 's1')
        t = self.a.messages(NOW - 60)[0]['text']
        self.assertNotIn('hunter2', t)
        self.assertNotIn('ghp_', t)


class Snapshot(Base):
    def test_non_proprietaire_rien(self):
        self.msg('assistant', 'x', NOW - 5, 's1')
        r = self.a.snapshot('u:autre', False, NOW - 60)
        self.assertEqual((r['enabled'], r['items']), (False, []))

    def test_source_en_panne_est_partielle(self):
        def boom():
            raise RuntimeError('x')
        a = alerts.Alerts(self.db, lambda: {}, lambda u: [], boom, lambda: {}, lambda: [], clock=lambda: NOW)
        r = a.snapshot('owner', True, None)
        self.assertEqual(r['partial'], ['atoi'])

    def test_sous_source_en_panne_garde_les_autres(self):
        def boom():
            raise RuntimeError('x')
        self.qcm = [{'set': 'lot1', 'id': 'q1', 'titre': 'Lot'}]
        a = alerts.Alerts(self.db, lambda: {}, lambda u: [], lambda: self.qcm, boom, lambda: [], clock=lambda: NOW)
        r = a.snapshot('owner', True, None)
        self.assertEqual(r['partial'], ['atoi'])
        self.assertEqual([i['id'] for i in r['items']], ['atoi:qcm:lot1'])
        self.assertEqual(r['now'], NOW)


class Route(unittest.TestCase):
    def test_route_proprietaire_et_refus(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        db = str(Path(tmp.name) / 'chat.db'); backend_api.ApiBackend(db, None)
        fake = alerts.Alerts(db, lambda: {}, lambda u: [], lambda: [{'set': 'l', 'id': 'q', 'titre': 'Lot'}], lambda: {}, lambda: [])
        old, old_n = server.ALERTS, server.NOTIFS
        server.ALERTS = fake
        self.addCleanup(lambda: setattr(server, 'ALERTS', old))
        srv = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]

        def get(path, cookie=True, token=False, who=None):
            c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
            h = {'X-Gona': '1'}
            if cookie:
                h['Cookie'] = 'gona_mc=' + server.COOKIE
            if token:
                h['X-MC-Token'] = 'fixture-token'
            ctx = patch.object(server.Handler, 'memoire_login', lambda s: who) if who else patch.object(server.Handler, 'authorized', server.Handler.authorized)
            with ctx, patch.object(server.Handler, 'authorized', (lambda s: True) if who else server.Handler.authorized):
                c.request('GET', path, headers=h)
                r = c.getresponse(); return r.status, json.loads(r.read() or b'{}')
        st, _ = get('/api/alerts', cookie=False)
        self.assertEqual(st, 401)
        st, body = get('/api/alerts?since=%d' % int(NOW))                       # navigateur du propriétaire
        self.assertEqual(st, 200)
        self.assertTrue(body.get('enabled'), body)
        self.assertTrue(any(i['id'] == 'atoi:qcm:l' for i in body['items']), body)
        st, body = get('/api/alerts', cookie=False, token=True)                   # jeton d'agent : aucune alerte privée
        self.assertEqual((st, body.get('enabled'), body.get('items')), (200, False, []))
        st, body = get('/api/alerts', cookie=False, who='u:autre')                 # autre compte
        self.assertEqual((st, body.get('enabled'), body.get('items')), (200, False, []))


if __name__ == '__main__':
    unittest.main()
