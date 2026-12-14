"""Candidatures : accès privé côté serveur et parcours HTTP complet sur boîte de banc. Données fictives, aucune émission."""
import base64
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import server
import bridge_token
import candidatures as C
from test_candidatures import make_source, PDF_A, PDF_B

OWNER = {'Cookie': 'gona_mc=fixture-cookie', 'X-Gona': '1', 'X-Arpagona': '1', 'Content-Type': 'application/json'}


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.root = root
        src = make_source(root / 'emploi')
        self.cands = C.Candidatures(root / 'data', source_dir=src, mail=C.FileMail(root / 'boite'), box='perso')
        self.patches = [patch.object(server, 'TOKEN', 'fixture-token'), patch.object(server, 'COOKIE', 'fixture-cookie'),
                        patch.object(server, 'CANDS', self.cands), patch.object(server, 'ACCESS_SECRET', 'secret-access'),
                        patch.object(server, 'BRIDGE_KEY', b'cle-pont-banc-de-test-assez-longue-0123456789')]
        for p in self.patches:
            p.start()
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever); self.thread.start()

    def tearDown(self):
        self.http.shutdown(); self.http.server_close(); self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def call(self, method, path, body=None, headers=None, raw=False):
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=10)
        h = dict(OWNER if headers is None else headers)
        c.request(method, path, json.dumps(body) if body is not None else None, h)
        r = c.getresponse(); data = r.read(); c.close()
        if raw:
            return r.status, data, dict(r.getheaders())
        try:
            return r.status, json.loads(data or b'{}')
        except ValueError:
            return r.status, {}

    # -- accès privé
    def test_non_authentifie_401_et_agent_403(self):
        self.assertEqual(self.call('GET', '/api/candidatures', headers={})[0], 401)
        self.assertEqual(self.call('POST', '/api/candidatures/importer', {}, headers={'X-Gona': '1', 'Content-Type': 'application/json'})[0], 401)
        agent = {'X-MC-Token': 'fixture-token', 'X-Gona': '1', 'Content-Type': 'application/json'}   # jeton de service sans session
        self.assertEqual(self.call('GET', '/api/candidatures', headers=agent)[0], 403)
        self.assertEqual(self.call('POST', '/api/candidatures/importer', {}, headers=agent)[0], 403)

    def test_compte_tiers_refuse_proprietaire_access_accepte(self):
        tiers = {'X-Gona-Access': 'secret-access', 'X-Auth-User': 'laura', 'X-Gona': '1', 'Content-Type': 'application/json'}
        proprio = dict(tiers, **{'X-Auth-User': 'Thibaud'})
        for path in ('/api/candidatures', '/api/candidatures/1', '/api/candidatures/export', '/api/candidatures/cv'):
            self.assertEqual(self.call('GET', path, headers=tiers)[0], 403, path)
        self.assertEqual(self.call('POST', '/api/candidatures/importer', {}, headers=tiers)[0], 403)
        self.assertEqual(self.call('POST', '/api/candidatures/1/relancer', {}, headers=tiers)[0], 403)
        self.assertEqual(self.call('GET', '/api/candidatures', headers=proprio)[0], 200)
        # /api/me ne révèle l'onglet qu'au propriétaire
        self.assertFalse(self.call('GET', '/api/me', headers=tiers)[1].get('candidatures'))
        self.assertTrue(self.call('GET', '/api/me', headers=proprio)[1].get('candidatures'))

    def test_pont_atlas_autre_login_refuse(self):
        tok = bridge_token.issue(b'cle-pont-banc-de-test-assez-longue-0123456789', 'laura', 600)
        with patch.object(server.config, 'BRIDGE_LOGINS', {'laura', 'thibaud'}):
            h = {'Cookie': bridge_token.COOKIE + '=' + tok, 'X-Gona': '1'}
            self.assertEqual(self.call('GET', '/api/candidatures', headers=h)[0], 403)
            tok2 = bridge_token.issue(b'cle-pont-banc-de-test-assez-longue-0123456789', 'thibaud', 600)
            h2 = {'Cookie': bridge_token.COOKIE + '=' + tok2, 'X-Gona': '1'}
            self.assertEqual(self.call('GET', '/api/candidatures', headers=h2)[0], 200)

    def test_module_absent_404_meme_authentifie(self):
        with patch.object(server, 'CANDS', None):
            self.assertEqual(self.call('GET', '/api/candidatures')[0], 404)
            self.assertEqual(self.call('POST', '/api/candidatures/importer', {})[0], 404)
            self.assertFalse(self.call('GET', '/api/me')[1].get('candidatures'))

    # -- parcours
    def test_parcours_complet_http(self):
        s, imp = self.call('POST', '/api/candidatures/importer', {})
        self.assertEqual((s, imp['crees']), (200, 3))
        s, L = self.call('GET', '/api/candidatures')
        self.assertEqual(L['compteurs']['total'], 3)
        alpha = next(d for d in L['dossiers'] if d['entreprise'].startswith('Alpha'))
        s, f = self.call('GET', '/api/candidatures/%d' % alpha['id'])
        self.assertEqual(f['canal'], 'formulaire')
        # édition + conflit
        s, f2 = self.call('POST', '/api/candidatures/%d' % alpha['id'], {'rev': f['rev'], 'champs': {'contact_email': 'rh@alpha-fictive.invalid'}})
        self.assertEqual(s, 200)
        s, err = self.call('POST', '/api/candidatures/%d' % alpha['id'], {'rev': f['rev'], 'champs': {'ville': 'X'}})
        self.assertEqual(s, 409); self.assertIn('courant', err)
        # brouillon
        body = {'rev': f2['rev'], 'a': 'rh@alpha-fictive.invalid', 'objet': 'Candidature', 'corps': 'Bonjour', 'cv_key': f2['cv_key']}
        s, r = self.call('POST', '/api/candidatures/%d/brouillon' % alpha['id'], body)
        self.assertEqual(s, 200); self.assertTrue(r['vue']['existe']); self.assertEqual(len(r['vue']['pieces']), 1)
        s, data, h = self.call('GET', '/api/candidatures/%d/piece?n=0' % alpha['id'], raw=True)
        self.assertEqual((s, data, h['Content-Type']), (200, PDF_A, 'application/pdf'))
        s, v = self.call('GET', '/api/candidatures/%d/brouillon' % alpha['id'])
        self.assertEqual(v['objet'], 'Candidature')
        # envoi : confirmation obligatoire
        s, f3 = self.call('GET', '/api/candidatures/%d' % alpha['id'])
        self.assertEqual(f3['statut'], 'brouillon'); self.assertIsNone(f3['envoye_le'])
        self.assertEqual(self.call('POST', '/api/candidatures/%d/etat' % alpha['id'], {'rev': f3['rev'], 'action': 'envoi_confirme'})[0], 400)
        s, f4 = self.call('POST', '/api/candidatures/%d/etat' % alpha['id'], {'rev': f3['rev'], 'action': 'envoi_confirme', 'confirme': True, 'date': '2026-12-01'})
        self.assertEqual((s, f4['statut']), (200, 'envoye'))
        s, rel = self.call('POST', '/api/candidatures/%d/relancer' % alpha['id'], {})
        self.assertEqual((s, rel['deja']), (200, False))
        s, rel2 = self.call('POST', '/api/candidatures/%d/relancer' % alpha['id'], {})
        self.assertEqual((s, rel2['deja']), (200, True))
        # CV d'aperçu par clé ; clé libre refusée
        s, cvs = self.call('GET', '/api/candidatures/cv')
        self.assertEqual(len(cvs['cv']), 2)
        self.assertEqual(self.call('GET', '/api/candidatures/cv/' + cvs['cv'][0]['key'], raw=True)[1][:5], b'%PDF-')
        self.assertEqual(self.call('GET', '/api/candidatures/cv/..%2F..%2Fetc%2Fhostname')[0], 404)
        # téléversement
        s, up = self.call('POST', '/api/candidatures/cv', {'nom': 'CV neuf.pdf', 'donnees': base64.b64encode(PDF_B).decode()})
        self.assertEqual(s, 201)
        # export privé
        s, ex = self.call('GET', '/api/candidatures/export')
        self.assertEqual(len(ex['dossiers']), 3)

    def test_aucune_donnee_personnelle_dans_les_reponses_d_erreur(self):
        s, e = self.call('GET', '/api/candidatures/999')
        self.assertEqual(s, 404)
        self.assertNotIn(str(self.root), json.dumps(e))


if __name__ == '__main__':
    unittest.main()
