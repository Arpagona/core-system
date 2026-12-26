"""Interface unique de Mission Control : toujours active, aucun retour à une autre interface.

Vérifie les fichiers servis (jetons posés d'emblée, aucun texte ni mécanisme de retour, CSS conditionné uniquement
par les jetons permanents) et le serveur (/api/proto retiré, /api/me sans bascule d'interface, anciens aperçus retirés).
"""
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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_tok = tempfile.NamedTemporaryFile('w', suffix='.token', delete=False); _tok.write('fixture-token'); _tok.close()
os.environ.setdefault('GONA_MC_TOKEN_FILE', _tok.name)
os.environ.setdefault('GONA_MC_LEGACY_TOKEN_FILE', _tok.name)
import server

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'web'
ELS = ['menu', 'fermer', 'couleur', 'mouvement', 'relief']
LEGACY_TEXT = re.compile(r"ancienne interface|essai d['’]interface|essayer la nouvelle|revenir à l['’]ancienne|"
                         r"garder quoi|remettre l['’]essai|retour possible|interface adoptée|compare avant et après|"
                         r"tout garder|tout retirer", re.I)
ANCIEN_PANNEAU = re.compile(r"px-foot|px-row|px-chip|px-sw|px-ap\b|px-fig|px-atoi|px-reglages|px-btn-back|px-vd|"
                            r"px-etat|px-statut|px-bloc|px-liste|data-px-owner")


def selecteurs_top(css):
    """Sélecteurs de premier niveau, @media parcourus, @keyframes ignorés."""
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    out, i, buf, depth, n = [], 0, '', 0, len(css)
    while i < n:
        ch = css[i]
        if depth == 0 and (css.startswith('@media', i) or css.startswith('@supports', i)):
            j = css.index('{', i); inner, d = '', 1; j += 1
            while j < n and d:
                if css[j] == '{': d += 1
                elif css[j] == '}': d -= 1
                if d: inner += css[j]
                j += 1
            out.extend(selecteurs_top(inner))
            i = j; buf = ''; continue
        if depth == 0 and css.startswith('@keyframes', i):
            j = css.index('{', i); d, j = 1, j + 1
            while j < n and d:
                if css[j] == '{': d += 1
                elif css[j] == '}': d -= 1
                j += 1
            i = j; buf = ''; continue
        if ch == '{':
            sel = buf.strip()
            if sel and depth == 0: out.append(sel)
            buf = ''; depth += 1
        elif ch == '}':
            depth -= 1; buf = ''
        elif depth == 0:
            buf += ch
        i += 1
    return out


def virgules(sel):
    out, depth, cur = [], 0, ''
    for ch in sel:
        depth += ch in '(['; depth -= ch in ')]'
        if depth == 0 and ch == ',':
            out.append(cur); cur = ''
        else:
            cur += ch
    return out + [cur]


class InterfaceUniqueFichiers(unittest.TestCase):
    def test_index_pose_les_cinq_jetons_et_charge_les_fichiers(self):
        h = (WEB / 'index.html').read_text(encoding='utf-8')
        m = re.search(r'<html[^>]*\sdata-px="([^"]+)"', h)
        self.assertIsNotNone(m, 'les jetons permanents doivent être posés dans <html data-px="…">')
        self.assertEqual(sorted(m.group(1).split()), sorted(ELS))
        self.assertIn('<script src="proto.js"></script>', h)
        self.assertLess(h.index('candidatures.css'), h.index('proto.css'))
        for ancien in ('style.css', 'alpha.css', 'pdca.css', 'task-tracking.css'):
            self.assertIn(ancien, h)

    def test_aucun_texte_de_retour_dans_les_fichiers_servis(self):
        trouves = []
        for f in sorted(WEB.glob('*')):
            if f.suffix not in ('.html', '.js', '.css'):
                continue
            for m in LEGACY_TEXT.finditer(f.read_text(encoding='utf-8')):
                trouves.append((f.name, m.group(0)))
        self.assertEqual(trouves, [], 'références visibles à une autre interface : %s' % trouves)

    def test_proto_js_sans_reseau_ni_etat_de_bascule(self):
        js = (WEB / 'proto.js').read_text(encoding='utf-8')
        self.assertNotIn('fetch(', js)
        self.assertNotIn('/api/proto', js)
        self.assertNotIn('/api/me', js)
        self.assertNotIn('localStorage.removeItem', js)
        self.assertIn('localStorage.getItem(KEYG)', js)          # seul l'état replié des groupes du menu est mémorisé
        self.assertNotIn('"arpagona.proto"', js)
        self.assertNotIn('data-px-owner', js)

    def test_anciennes_adresses_ne_laissent_aucun_parametre(self):
        js = (WEB / 'proto.js').read_text(encoding='utf-8')
        self.assertIn('searchParams.delete("proto")', js)
        self.assertRegex(js, r'history\.replaceState')            # nettoyage sans rechargement : aucune boucle

    def test_aucun_element_de_l_ancien_panneau(self):
        for name in ('proto.css', 'proto.js', 'index.html'):
            txt = (WEB / name).read_text(encoding='utf-8')
            m = ANCIEN_PANNEAU.search(txt)
            self.assertIsNone(m, '%s contient encore %s' % (name, m and m.group(0)))

    def test_proto_css_chaque_regle_conditionnee_ou_base_minimale(self):
        selecteurs = []
        for sel in selecteurs_top((WEB / 'proto.css').read_text(encoding='utf-8')):
            selecteurs.extend(p.strip() for p in virgules(sel))
        libres = [p for p in selecteurs if p and not p.startswith(':root') and 'data-px' not in p
                  and p not in ('.px-gt', '.px-x')]
        self.assertEqual(libres, [], 'règles sans jeton permanent : ' + ', '.join(libres))

    def test_bandeau_blanc_jamais_touche(self):
        css = (WEB / 'proto.css').read_text(encoding='utf-8')
        for motif in ('header.bar', '.bar ', '.bar{', '.brand', '#clock'):
            self.assertNotIn(motif, re.sub(r'/\*.*?\*/', '', css, flags=re.S), motif)

    def test_mouvement_reduit_respecte(self):
        css = (WEB / 'proto.css').read_text(encoding='utf-8')
        self.assertIn('prefers-reduced-motion:reduce', css); self.assertIn('prefers-reduced-motion:no-preference', css)
        self.assertNotIn('transition:all', css.replace(' ', ''))
        self.assertNotIn('scale(0)', css.replace(' ', ''))

    def test_anciens_apercus_generes_et_module_retires(self):
        self.assertFalse((WEB / 'proto-img').exists())
        self.assertFalse((ROOT / 'proto.py').exists())
        self.assertFalse((ROOT / 'tests/e2e/proto_apercus.mjs').exists())


class InterfaceUniqueHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def call(self, method, path, auth=True, body=None):
        h = {'X-Gona': '1', 'Content-Type': 'application/json'}
        if auth:
            h['X-MC-Token'] = 'fixture-token'
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        c.request(method, path, json.dumps(body) if body is not None else None, h)
        r = c.getresponse(); raw = r.read(); st = r.status; ct = r.getheader('Content-Type') or ''; c.close()
        try:
            data = json.loads(raw) if raw else None
        except ValueError:
            data = raw
        return st, ct, data

    def test_me_sans_bascule_d_interface(self):
        st, _, me = self.call('GET', '/api/me')
        self.assertEqual(st, 200)
        self.assertNotIn('proto', me)

    def test_routes_proto_retirees(self):
        self.assertEqual(self.call('GET', '/api/proto')[0], 404)
        self.assertEqual(self.call('POST', '/api/proto', body={'on': {'menu': True}})[0], 404)

    def test_anciens_apercus_non_servis(self):
        self.assertEqual(self.call('GET', '/proto-img/menu-avant.png')[0], 404)
        self.assertEqual(self.call('GET', '/proto-img/../../server.py')[0], 404)

    def test_interface_et_fichiers_servis(self):
        for name, ctype in (('proto.js', 'javascript'), ('proto.css', 'css')):
            st, ct, body = self.call('GET', '/' + name, auth=False)
            self.assertEqual(st, 200, name); self.assertIn(ctype, ct); self.assertTrue(body)
        st, _, html = self.call('GET', '/', auth=False)
        self.assertEqual(st, 200)
        raw = html.decode('utf-8') if isinstance(html, bytes) else json.dumps(html)
        self.assertIn('data-px="menu fermer couleur mouvement relief"', raw)
        self.assertIsNone(LEGACY_TEXT.search(raw))


if __name__ == '__main__':
    unittest.main()
