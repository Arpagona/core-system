"""Essai d'interface réversible : état serveur, réservé au propriétaire, coupure d'urgence, ancienne interface intacte."""
import http.client
import json
import os
import re
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import proto
import server

WEB = Path(__file__).resolve().parents[1] / 'web'


class ProtoModule(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.p = proto.Proto(t / 'etat.json', t / 'journal.jsonl')

    def tearDown(self):
        self.tmp.cleanup()

    def test_defaut_essai_complet(self):
        s = self.p.state()
        self.assertTrue(all(s['on'].values()))
        self.assertEqual(set(s['on']), set(proto.ELEMENTS))
        self.assertTrue(all(v == 'essai' for v in s['verdict'].values()))

    def test_elements_independants(self):
        self.p.update(on={'menu': False})
        s = self.p.state()
        self.assertFalse(s['on']['menu'])
        self.assertTrue(all(s['on'][k] for k in proto.ELEMENTS if k != 'menu'))
        self.p.update(on={'relief': False}, verdict={'relief': 'retire', 'couleur': 'garde'})
        s = self.p.state()
        self.assertFalse(s['on']['menu']); self.assertFalse(s['on']['relief'])
        self.assertEqual((s['verdict']['relief'], s['verdict']['couleur'], s['verdict']['menu']), ('retire', 'garde', 'essai'))

    def test_retour_ancienne_interface_puis_reprise(self):
        self.p.update(on={k: False for k in proto.ELEMENTS})
        self.assertFalse(any(self.p.state()['on'].values()))
        self.p.update(on={k: True for k in proto.ELEMENTS})
        self.assertTrue(all(self.p.state()['on'].values()))

    def test_refus_entrees_invalides(self):
        for kw in ({'on': {'inconnu': True}}, {'on': {'menu': 'oui'}}, {'verdict': {'menu': 'peut-etre'}}, {'verdict': {'x': 'garde'}}, {'on': ['menu']}):
            with self.assertRaises(proto.ProtoError, msg=kw):
                self.p.update(**kw)
        self.assertFalse(self.p.state_file.exists())

    def test_fichier_corrompu_retombe_sur_defaut(self):
        self.p.state_file.write_text('{pas du json')
        self.assertTrue(all(self.p.state()['on'].values()))

    def test_ecriture_privee_et_journal(self):
        self.p.update(on={'menu': False}, source='test')
        self.assertEqual(oct(self.p.state_file.stat().st_mode & 0o777), '0o600')
        ligne = json.loads(self.p.log_file.read_text().splitlines()[-1])
        self.assertEqual((ligne['source'], ligne['on']), ('test', {'menu': False}))

    def test_coupure_totale(self):
        off = proto.Proto(Path(self.tmp.name) / 'e.json', Path(self.tmp.name) / 'j.jsonl', enabled=False)
        s = off.state()
        self.assertFalse(s['enabled']); self.assertFalse(any(s['on'].values()))
        with self.assertRaises(proto.ProtoError):
            off.update(on={'menu': True})


class ProtoHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        t = Path(cls.tmp.name)
        cls.patch = patch.object(server, 'PROTO', proto.Proto(t / 'e.json', t / 'j.jsonl'))
        cls.patch.start()
        cls.srv = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close(); cls.patch.stop(); cls.tmp.cleanup()

    def call(self, method, path, body=None, owner=True, who=None):
        h = {'X-Gona': '1', 'Content-Type': 'application/json'}
        if owner:
            h['X-MC-Token'] = 'fixture-token'
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        ctx = patch.object(server.Handler, 'memoire_login', lambda s: who) if who else patch.object(server.Handler, 'authorized', server.Handler.authorized)
        with ctx:
            if who:   # identité non propriétaire mais authentifiée
                with patch.object(server.Handler, 'authorized', lambda s: True):
                    c.request(method, path, json.dumps(body) if body is not None else None, h)
                    r = c.getresponse(); data = r.read()
            else:
                c.request(method, path, json.dumps(body) if body is not None else None, h)
                r = c.getresponse(); data = r.read()
        c.close()
        try:
            return r.status, json.loads(data)
        except ValueError:
            return r.status, data

    def test_proprietaire_lit_ecrit_et_me_annonce(self):
        st, me = self.call('GET', '/api/me')
        self.assertEqual(st, 200); self.assertTrue(me['proto'])
        st, s = self.call('GET', '/api/proto')
        self.assertTrue(s['enabled']); self.assertTrue(all(s['on'].values()))
        st, s = self.call('POST', '/api/proto', {'on': {'menu': False}, 'verdict': {'menu': 'retire'}, 'source': 'test'})
        self.assertEqual(st, 200); self.assertFalse(s['on']['menu'])
        st, s = self.call('GET', '/api/proto')
        self.assertEqual((s['on']['menu'], s['verdict']['menu'], s['on']['relief']), (False, 'retire', True))
        st, s = self.call('POST', '/api/proto', {'on': {k: True for k in proto.ELEMENTS}, 'verdict': {k: 'essai' for k in proto.ELEMENTS}})
        self.assertTrue(all(s['on'].values()))

    def test_requete_invalide(self):
        st, e = self.call('POST', '/api/proto', {'on': {'menu': 'oui'}})
        self.assertEqual(st, 400)

    def test_anonyme_refuse(self):
        self.assertEqual(self.call('GET', '/api/proto', owner=False)[0], 401)
        self.assertEqual(self.call('GET', '/api/me', owner=False)[0], 401)
        self.assertIn(self.call('POST', '/api/proto', {'on': {'menu': False}}, owner=False)[0], (401, 403))

    def test_autre_compte_ne_voit_rien_et_ne_peut_rien_changer(self):
        st, me = self.call('GET', '/api/me', owner=False, who='laura')
        self.assertEqual(st, 200); self.assertFalse(me['proto'])
        st, s = self.call('GET', '/api/proto', owner=False, who='laura')
        self.assertEqual(s, {'enabled': False})
        st, e = self.call('POST', '/api/proto', {'on': {'menu': False}}, owner=False, who='laura')
        self.assertEqual(st, 403)

    def test_coupure_serveur(self):
        t = Path(self.tmp.name)
        with patch.object(server, 'PROTO', proto.Proto(t / 'x.json', t / 'x.jsonl', enabled=False)):
            st, me = self.call('GET', '/api/me')
            self.assertFalse(me['proto'])
            self.assertEqual(self.call('GET', '/api/proto')[1], {'enabled': False})
            self.assertEqual(self.call('POST', '/api/proto', {'on': {'menu': True}})[0], 403)

    def test_fichiers_servis_et_empreinte(self):
        for name, ctype in (('proto.js', 'javascript'), ('proto.css', 'css')):
            c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10); c.request('GET', '/' + name)
            r = c.getresponse(); body = r.read(); c.close()
            self.assertEqual(r.status, 200, name); self.assertIn(ctype, r.getheader('Content-Type')); self.assertTrue(body)
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10); c.request('GET', '/proto-img/menu-avant.png')
        r = c.getresponse(); r.read(); c.close()
        self.assertEqual(r.status, 200)
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10); c.request('GET', '/proto-img/../../server.py')
        r = c.getresponse(); r.read(); c.close()
        self.assertNotEqual(r.status, 200)


class AncienneInterfaceIntacte(unittest.TestCase):
    """Le CSS du prototype ne vise que <html data-px~=…> ou ses propres éléments .px-* : sans jeton, l'ancienne interface est inchangée."""

    def test_chaque_regle_est_conditionnee(self):
        css = re.sub(r'/\*.*?\*/', '', (WEB / 'proto.css').read_text(encoding='utf-8'), flags=re.S)
        sans_media = re.sub(r'@media[^{]*\{', '', css)
        sans_media = re.sub(r'@keyframes\s+[\w-]+\s*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}', '', sans_media)   # images clés : sans effet tant qu'aucune règle conditionnée ne les appelle

        def virgules(sel):   # découpe aux virgules de premier niveau (pas dans :is(…))
            out, depth, cur = [], 0, ''
            for ch in sel:
                depth += ch in '(['; depth -= ch in ')]'
                if ch == ',' and depth == 0:
                    out.append(cur); cur = ''
                else:
                    cur += ch
            return out + [cur]
        libres = []
        for sel in re.findall(r'(?:^|[}\n])\s*([^@{}\n][^{}]*)\{', sans_media):
            for part in virgules(sel):
                part = part.strip()
                if not part or part.startswith(':root') or 'data-px' in part or part.startswith('.px-'):
                    continue
                libres.append(part)
        self.assertEqual(libres, [], 'règles hors jeton : ' + ', '.join(libres))

    def test_bandeau_blanc_jamais_touche(self):
        css = (WEB / 'proto.css').read_text(encoding='utf-8')
        for motif in ('header.bar', '.bar ', '.bar{', '.brand', '#clock'):
            self.assertNotIn(motif, re.sub(r'/\*.*?\*/', '', css, flags=re.S), motif)

    def test_index_charge_le_prototype_en_dernier_et_garde_l_ancien(self):
        h = (WEB / 'index.html').read_text(encoding='utf-8')
        self.assertLess(h.index('candidatures.css'), h.index('proto.css'))
        for ancien in ('style.css', 'alpha.css', 'pdca.css', 'task-tracking.css'):
            self.assertIn(ancien, h)

    def test_mouvement_reduit_respecte(self):
        css = (WEB / 'proto.css').read_text(encoding='utf-8')
        self.assertIn('prefers-reduced-motion:reduce', css); self.assertIn('prefers-reduced-motion:no-preference', css)
        self.assertNotIn('transition:all', css.replace(' ', ''))
        self.assertNotIn('scale(0)', css.replace(' ', ''))


if __name__ == '__main__':
    unittest.main()
