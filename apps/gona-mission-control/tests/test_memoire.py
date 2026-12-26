"""GONA personnelle — « Ce que l'agent retient » : droits, refus croisé, oubli réel dans le moteur, traçabilité.
Chaîne : navigateur (client HTTP) -> serveur Mission Control réel -> Memoire -> faux Hindsight (comportement 1.2.1).
Deux identités fictives (pont Atlas simulé : alice, bruno) ; une troisième (externe) n'a pas de mémoire."""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import bridge_token  # noqa: E402
import config  # noqa: E402
import memoire  # noqa: E402
import server  # noqa: E402
from fake_hindsight import FakeHindsight  # noqa: E402

KEY = b'k' * 40
BANKS = {'alice': 'bank-alice', 'bruno': 'bank-bruno', 'owner': 'bank-alice'}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.hs = FakeHindsight()
        conf = memoire.MemoireConfig(self.hs.url, 'cle-fictive', '', dict(BANKS), verify_seconds=1.5, poll_seconds=0.05)
        self._old = (server.MEMOIRE, server.BRIDGE_KEY, config.BRIDGE_LOGINS, server.MEMOIRE_AUDIT)
        server.MEMOIRE = memoire.Memoire(conf, memoire.Console(conf.console_url, conf.console_token, set(BANKS.values())))
        server.BRIDGE_KEY, config.BRIDGE_LOGINS = KEY, {'alice', 'bruno', 'externe'}
        server.MEMOIRE_AUDIT = Path(self.tmp.name) / 'audit.jsonl'
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.port = self.srv.server_address[1]
        self.marks = {}
        self.a1 = self.hs.add_doc('bank-alice', 'sess-a1', 'Alice : Camille paie à 45 jours fin de mois.', ['Camille paie à 45 jours fin de mois.'])
        self.a2 = self.hs.add_doc('bank-alice', 'sess-a2', 'Alice : je range mes échantillons dans le casier ZZ-91.',
                                  ['Alice range ses échantillons dans le casier ZZ-91.'])
        self.b1 = self.hs.add_doc('bank-bruno', 'sess-b1', 'Bruno : le casier s\'appelle Opaline-B1.', ['Bruno utilise le casier Opaline-B1.'])

    def tearDown(self):
        server.MEMOIRE, server.BRIDGE_KEY, config.BRIDGE_LOGINS, server.MEMOIRE_AUDIT = self._old
        self.srv.shutdown(); self.srv.server_close(); self.hs.stop(); self.tmp.cleanup()

    def call(self, login, method, path, body=None, token=False):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        h = {'X-Gona': '1', 'Content-Type': 'application/json'}
        if login:
            h['Cookie'] = bridge_token.COOKIE + '=' + bridge_token.issue(KEY, login, 600)
        if token:
            h['Cookie'] = 'gona_mc=' + server.COOKIE
        c.request(method, path, json.dumps(body) if body is not None else None, h)
        r = c.getresponse(); raw = r.read(); c.close()
        return r.status, json.loads(raw or b'{}')

    def facts(self, login, **kw):
        st, d = self.call(login, 'GET', '/api/memoire', **kw)
        self.assertEqual(st, 200, d)
        return d['faits'], d

    def find(self, facts, needle):
        f = [x for x in facts if needle in x['texte']]
        self.assertEqual(len(f), 1, (needle, [x['texte'] for x in facts]))
        return f[0]

    def write(self, login, op, fact, **extra):
        body = {'zone': 'perso', 'id': fact['id'], 'empreinte': fact['empreinte'], 'confirme': True}; body.update(extra)
        return self.call(login, 'POST', '/api/memoire/' + op, body)


class Consultation(Base):
    def test_chacun_voit_sa_banque_jamais_celle_de_l_autre(self):
        fa, d = self.facts('alice')
        ta = ' '.join(f['texte'] for f in fa)
        self.assertIn('ZZ-91', ta); self.assertNotIn('Opaline', ta)
        self.assertIs(d['equipe'], False)
        fb, _ = self.facts('bruno')
        tb = ' '.join(f['texte'] for f in fb)
        self.assertIn('Opaline-B1', tb); self.assertNotIn('ZZ-91', tb)

    def test_portee_source_droits(self):
        f = self.find(self.facts('alice')[0], 'ZZ-91')
        self.assertEqual(f['portee'], 'privé'); self.assertTrue(f['droits']['oublier']); self.assertTrue(f['source']['disponible'])
        st, s = self.call('alice', 'GET', '/api/memoire/source?id=' + f['id'])
        self.assertEqual(st, 200); self.assertIn('casier ZZ-91', s['extrait'])

    def test_session_sans_memoire_ou_sans_session(self):
        self.assertEqual(self.call('externe', 'GET', '/api/memoire')[0], 403)   # authentifié, sans banque
        self.assertEqual(self.call(None, 'GET', '/api/memoire')[0], 401)
        self.assertEqual(self.call('inconnu', 'GET', '/api/memoire')[0], 401)    # pont non autorisé

    def test_proprietaire_local_utilise_son_identite_de_config(self):
        st, d = self.call(None, 'GET', '/api/memoire', token=True)
        self.assertEqual(st, 200); self.assertIn('ZZ-91', json.dumps(d, ensure_ascii=False))

    def test_fichiers_de_l_ecran_servis(self):
        for name in ('memoire-ui.js', 'memoire-view.js'):
            c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10); c.request('GET', '/' + name)
            r = c.getresponse(); body = r.read(); c.close()
            self.assertEqual(r.status, 200, name); self.assertIn(b'Memoire', body)

    def test_zone_equipe_absente(self):
        f = self.find(self.facts('alice')[0], 'ZZ-91')
        st, d = self.call('alice', 'POST', '/api/memoire/oublier', {'zone': 'equipe', 'id': f['id'], 'empreinte': f['empreinte'], 'confirme': True})
        self.assertEqual(st, 404)

    def test_me_annonce_la_memoire_seulement_aux_comptes_mappes(self):
        self.assertIs(self.call('alice', 'GET', '/api/me')[1]['memoire'], True)
        self.assertIs(self.call('externe', 'GET', '/api/me')[1]['memoire'], False)


class Droits(Base):
    def test_refus_croise(self):
        fb = self.find(self.facts('bruno')[0], 'Opaline')
        # Alice tente d'agir sur le souvenir de Bruno avec son identifiant exact, puis avec un nom de banque forgé.
        self.assertEqual(self.write('alice', 'oublier', fb)[0], 404)
        self.assertEqual(self.write('alice', 'corriger', fb, texte='piraté')[0], 404)
        self.assertEqual(self.call('alice', 'POST', '/api/memoire/oublier', dict(zone='perso', bank='bank-bruno', id=fb['id'], empreinte=fb['empreinte'], confirme=True))[0], 404)
        self.assertEqual(self.call('alice', 'GET', '/api/memoire/source?id=' + fb['id'])[0], 404)
        self.assertEqual(self.call('externe', 'POST', '/api/memoire/oublier', dict(zone='perso', id=fb['id'], empreinte=fb['empreinte'], confirme=True))[0], 403)
        self.assertIn('Opaline-B1', self.hs.everything_recalled('bank-bruno'))

    def test_confirmation_et_empreinte(self):
        f = self.find(self.facts('alice')[0], 'ZZ-91')
        st, _ = self.call('alice', 'POST', '/api/memoire/oublier', dict(zone='perso', id=f['id'], empreinte=f['empreinte']))
        self.assertEqual(st, 400)
        st, _ = self.call('alice', 'POST', '/api/memoire/oublier', dict(zone='perso', id=f['id'], empreinte='faux', confirme=True))
        self.assertEqual(st, 409)
        self.assertIn('ZZ-91', self.hs.everything_recalled('bank-alice'))

    def test_console_bornee(self):
        con = server.MEMOIRE.console
        for method, path, body in [('DELETE', '/v1/default/banks/bank-alice', None), ('GET', '/v1/default/banks/autre/memories/list', None),
                                   ('POST', '/v1/default/banks/bank-alice/memories', {'items': []}),
                                   ('PATCH', '/v1/default/banks/bank-alice/memories/' + 'a' * 8, {'state': 'valid'}),
                                   ('PATCH', '/v1/default/banks/bank-alice/memories/' + 'a' * 8, {'tags': ['x']}),
                                   ('GET', '/v1/default/banks/bank-alice/../bank-bruno/memories/list', None),
                                   ('POST', '/v1/default/banks/bank-alice/reflect', {})]:
            with self.assertRaises(memoire.MemoireError, msg=(method, path)):
                con.call(method, path, body)


class Oubli(Base):
    def test_oubli_efface_dans_le_moteur(self):
        f = self.find(self.facts('alice')[0], 'ZZ-91')
        st, d = self.write('alice', 'oublier', f)
        self.assertEqual(st, 200, d); self.assertTrue(d['verification']['verifie'])
        self.assertNotIn('ZZ-91', self.hs.everything_recalled('bank-alice'))     # moteur, pas écran
        self.assertNotIn('ZZ-91', json.dumps(self.facts('alice')[0], ensure_ascii=False))
        self.assertIn('Camille', self.hs.everything_recalled('bank-alice'))     # l'autre souvenir reste
        self.assertIn('Opaline-B1', self.hs.everything_recalled('bank-bruno'))   # l'autre banque aussi

    def test_correction_remplace_et_prouve(self):
        f = self.find(self.facts('alice')[0], '45 jours')
        st, d = self.write('alice', 'corriger', f, texte='Camille paie à 60 jours fin de mois.')
        self.assertEqual(st, 200, d); self.assertTrue(d['verification']['verifie'])
        t = ' '.join(x['texte'] for x in self.facts('alice')[0])
        self.assertIn('60 jours', t); self.assertNotIn('45 jours', t)
        self.assertIn('conservée', d['verification']['source_brute'])          # limite documentée : échange brut

    def test_preuve_non_complaisante(self):
        self.hs.sticky = True   # moteur défaillant : garde les synthèses d'un fait invalidé ; l'échange porte un 2e souvenir
        self.hs.add_doc('bank-alice', 'sess-a3', 'Alice : Valdorine fournit le gabarit Brumaline-A1 ; le délai est de 12 jours.',
                        ['Le gabarit Brumaline-A1 vient de Valdorine.', 'Le délai de Valdorine est de 12 jours.'])
        f = self.find(self.facts('alice')[0], 'Brumaline-A1')
        st, d = self.write('alice', 'oublier', f)
        self.assertEqual(st, 200); self.assertFalse(d['verification']['verifie'])

    def test_journal_sans_contenu(self):
        f = self.find(self.facts('alice')[0], 'ZZ-91')
        self.write('alice', 'oublier', f)
        self.write('bruno', 'oublier', f)   # refus croisé tracé aussi
        log = (Path(self.tmp.name) / 'audit.jsonl').read_text(encoding='utf-8')
        self.assertIn('"action": "oublier"', log); self.assertIn('refus 404', log)
        for needle in ('ZZ-91', 'casier', 'Camille', 'Opaline'):
            self.assertNotIn(needle, log)


class Config(unittest.TestCase):
    def test_chargement(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'k').write_text('cle\n')
            (Path(d) / 'c.json').write_text(json.dumps({'url': 'http://127.0.0.1:1/', 'key_file': str(Path(d) / 'k'), 'banks': {'owner': 'gpt5'}}))
            c = memoire.MemoireConfig.load(Path(d) / 'c.json')
            self.assertEqual((c.console_url, c.console_token, c.team_bank, c.banks), ('http://127.0.0.1:1', 'cle', '', {'owner': 'gpt5'}))
            (Path(d) / 'c.json').write_text(json.dumps({'url': 'http://x', 'key_file': str(Path(d) / 'k'), 'banks': {'owner': '../x'}}))
            with self.assertRaises(ValueError):
                memoire.MemoireConfig.load(Path(d) / 'c.json')


if __name__ == '__main__':
    unittest.main()
