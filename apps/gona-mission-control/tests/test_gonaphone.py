"""GONA Phone — accès privé au téléphone Android dédié : bornes, prise en main exclusive, refus, parcours HTTP.
Appareil simulé (aucun adb réel, aucun réseau sortant), données 100 % fictives."""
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
import gonaphone as G

PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 64
S_A = 'a' * 32
S_B = 'b' * 32


class Horloge:
    def __init__(self, t=1_800_000_000):
        self.t = t

    def __call__(self):
        return self.t


class FauxAdb:
    """Répond comme adb SANS réseau : enregistre chaque commande reçue (liste d'arguments, jamais un shell)."""

    def __init__(self, etat='device', png=PNG, taille='Physical size: 1080x2400\n'):
        self.etat, self.png, self.taille, self.appels = etat, png, taille, []

    def __call__(self, args, binaire=False):
        self.appels.append(list(args))
        if args == ['get-state']:
            if self.etat is None:
                raise G.GonaPhoneError(502, 'Commande refusée par l’appareil')
            return self.etat
        if args == ['shell', 'wm', 'size']:
            return self.taille
        if args == ['exec-out', 'screencap', '-p']:
            return self.png
        if args[:3] == ['shell', 'input', 'tap'] or args[:3] == ['shell', 'input', 'swipe'] or args[:3] == ['shell', 'input', 'keyevent']:
            return ''
        raise AssertionError('commande inattendue : %r' % (args,))


class ModuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.h = Horloge()
        self.adb = FauxAdb()
        self.gp = G.GonaPhone(self.tmp.name, serial='emulator-5580', adb_path='/faux/adb', ttl=60,
                              clock=self.h, runner=self.adb)

    def tearDown(self):
        self.tmp.cleanup()

    # -- état borné
    def test_etat_pret(self):
        e = self.gp.etat()
        self.assertTrue(e['pret'])
        self.assertEqual(e['serie'], 'emulator-5580')
        self.assertEqual(e['taille'], {'l': 1080, 'h': 2400})
        self.assertIsNone(e['prise'])

    def test_etat_absent(self):
        self.adb.etat = None
        e = self.gp.etat()
        self.assertFalse(e['pret'])
        self.assertEqual(e['etat'], 'absent')

    # -- capture
    def test_ecran_renvoie_le_png_sans_l_ecrire(self):
        png = self.gp.ecran(S_A)
        self.assertTrue(png.startswith(b'\x89PNG'))
        ecrits = [p.name for p in Path(self.tmp.name).rglob('*') if p.is_file()]
        self.assertNotIn('ecran.png', ecrits)
        self.assertEqual([n for n in ecrits if n.endswith('.png')], [])

    def test_ecran_illisible_refuse(self):
        self.adb.png = b'pas un png'
        with self.assertRaises(G.GonaPhoneError) as e:
            self.gp.ecran(S_A)
        self.assertEqual(e.exception.status, 502)

    def test_capture_trop_grosse_refusee(self):
        self.adb.png = PNG + b'\x00' * (G.TAILLE_MAX_CAPTURE + 1)
        with self.assertRaises(G.GonaPhoneError) as e:
            self.gp.ecran(S_A)
        self.assertEqual(e.exception.status, 502)

    # -- numéro de série fixe : jamais par le client, toujours en tête de la commande
    def test_serie_toujours_en_tete_des_commandes(self):
        args = []
        self.gp.runner = lambda a, binaire=False: (args.append(list(a)), PNG if binaire else 'device')[1]
        self.gp.ecran(S_A)
        self.assertEqual(args[0], ['exec-out', 'screencap', '-p'])
        self.assertTrue(all(isinstance(x, str) for x in args[0]))

    # -- aucun shell générique
    def test_aucune_operation_de_shell_libre(self):
        methodes = {n for n, v in vars(G.GonaPhone).items() if not n.startswith('_') and callable(v)}
        self.assertEqual(methodes, {'etat', 'ecran', 'tactile', 'touche', 'prendre', 'liberer'})
        for interdit in ('shell', 'exec', 'cmd', 'texte', 'clavier', 'installer', 'fichier'):
            self.assertFalse(any(interdit in n for n in methodes), interdit)

    def test_aucune_saisie_de_texte(self):
        with self.assertRaises(G.GonaPhoneError) as e:
            self.gp.tactile(S_A, {'action': 'text', 'texte': 'motdepasse'})
        self.assertEqual(e.exception.status, 400)
        self.gp.ecran(S_A)
        self.assertNotIn('text', json.dumps(self.adb.appels))

    def test_touche_hors_liste_refusee(self):
        for nom in ('a', 'texte', 'KEYCODE_A', '', None, 4):
            with self.assertRaises(G.GonaPhoneError) as e:
                self.gp.touche(S_A, {'touche': nom})
            self.assertEqual(e.exception.status, 400)

    def test_trois_touches_systeme(self):
        for nom, code in (('retour', '4'), ('accueil', '3'), ('recentes', '187')):
            self.adb.appels.clear()
            self.gp.touche(S_A, {'touche': nom})
            self.assertEqual(self.adb.appels, [['shell', 'input', 'keyevent', code]])

    # -- appui et glissement bornés à l'écran
    def test_appui_valide(self):
        self.assertEqual(self.gp.tactile(S_A, {'action': 'tap', 'x': 10, 'y': 20})['action'], 'tap')
        self.assertIn(['shell', 'input', 'tap', '10', '20'], self.adb.appels)

    def test_appui_hors_ecran_refuse(self):
        for b in ({'action': 'tap', 'x': 1080, 'y': 10}, {'action': 'tap', 'x': 10, 'y': 2400},
                  {'action': 'tap', 'x': -1, 'y': 10}, {'action': 'tap', 'x': '10', 'y': 10},
                  {'action': 'tap', 'x': True, 'y': 10}, {'action': 'tap', 'x': 10.5, 'y': 10}):
            with self.assertRaises(G.GonaPhoneError) as e:
                self.gp.tactile(S_A, b)
            self.assertEqual(e.exception.status, 400)

    def test_glissement_borne(self):
        self.assertEqual(self.gp.tactile(S_A, {'action': 'swipe', 'x': 1, 'y': 2, 'x2': 3, 'y2': 4, 'ms': 300})['action'], 'swipe')
        self.assertIn(['shell', 'input', 'swipe', '1', '2', '3', '4', '300'], self.adb.appels)
        for ms in (10, 9999, 'vite'):
            with self.assertRaises(G.GonaPhoneError) as e:
                self.gp.tactile(S_A, {'action': 'swipe', 'x': 1, 'y': 2, 'x2': 3, 'y2': 4, 'ms': ms})
            self.assertEqual(e.exception.status, 400)

    # -- identifiant de session
    def test_session_invalide_refusee(self):
        for s in ('', 'abc', 'Z' * 32, '../x', 'a' * 200, None):
            with self.assertRaises(G.GonaPhoneError) as e:
                self.gp.prendre(s)
            self.assertEqual(e.exception.status, 400)

    # -- prise en main exclusive
    def test_prise_exclusive(self):
        self.gp.prendre(S_A)
        self.assertTrue(self.gp.ecran(S_A).startswith(b'\x89PNG'))
        with self.assertRaises(G.GonaPhoneError) as e:
            self.gp.ecran(S_B)
        self.assertEqual(e.exception.status, 409)
        with self.assertRaises(G.GonaPhoneError) as e:
            self.gp.tactile(S_B, {'action': 'tap', 'x': 1, 'y': 1})
        self.assertEqual(e.exception.status, 409)
        self.assertEqual(self.gp.etat()['prise']['reste_s'], 60)

    def test_liberation_par_la_autre_session_refusee(self):
        self.gp.prendre(S_A)
        self.assertEqual(self.gp.liberer(S_B)['libere'], False)
        self.assertTrue(self.gp.etat()['prise'])
        self.assertEqual(self.gp.liberer(S_A)['libere'], True)
        self.assertIsNone(self.gp.etat()['prise'])

    def test_prise_expire_sans_activite(self):
        self.gp.prendre(S_A)
        self.h.t += 61
        self.assertIsNone(self.gp.etat()['prise'])
        self.assertTrue(self.gp.ecran(S_B).startswith(b'\x89PNG'))   # l'écran libre se prend au premier regard

    def test_activite_renouvelle_la_prise(self):
        self.gp.prendre(S_A)
        self.h.t += 50
        self.gp.ecran(S_A)
        self.h.t += 50
        self.assertEqual(self.gp.etat()['prise']['reste_s'] > 0, True)
        with self.assertRaises(G.GonaPhoneError):
            self.gp.ecran(S_B)

    def test_prise_forcee_par_le_proprietaire(self):
        self.gp.prendre(S_A)
        self.gp.prendre(S_B, maintenant=True)
        self.assertTrue(self.gp.ecran(S_B).startswith(b'\x89PNG'))
        with self.assertRaises(G.GonaPhoneError):
            self.gp.ecran(S_A)

    # -- configuration
    def test_module_coupe_par_defaut(self):
        self.assertFalse(G.actif({}))
        self.assertTrue(G.actif({'GONA_MC_GONAPHONE': '1'}))

    def test_proprietaire_par_defaut_et_equipe_refusee(self):
        self.assertTrue(G.proprietaire('thibaud', {}))
        self.assertTrue(G.proprietaire('Thibaud', {}))
        self.assertFalse(G.proprietaire('laura', {}))
        self.assertFalse(G.proprietaire('', {}))

    def test_serie_mal_configuree(self):
        with self.assertRaises(G.GonaPhoneError):
            G.serie({'GONA_MC_GONAPHONE_SERIE': 'emulator-5580; rm -rf /'})


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.adb = FauxAdb()
        self.gp = G.GonaPhone(Path(self.tmp.name) / 'data', serial='emulator-5580', adb_path='/faux/adb',
                              ttl=60, runner=self.adb)
        self.patches = [patch.object(server, 'TOKEN', 'fixture-token'), patch.object(server, 'COOKIE', 'fixture-cookie'),
                        patch.object(server, 'GP', self.gp), patch.object(server, 'ACCESS_SECRET', 'secret-access')]
        for p in self.patches:
            p.start()
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.thread = threading.Thread(target=self.http.serve_forever); self.thread.start()
        self.hote = '127.0.0.1:%d' % self.http.server_port

    def tearDown(self):
        self.http.shutdown(); self.http.server_close(); self.thread.join()
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def entetes(self, session=S_A, base=None):
        h = {'Cookie': 'gona_mc=fixture-cookie', 'X-Gona': '1', 'Content-Type': 'application/json',
             'Origin': 'http://' + self.hote, 'Sec-Fetch-Site': 'same-origin', 'X-Gona-Session': session}
        if base is not None:
            h = base
        return h

    def call(self, method, path, body=None, headers=None, raw=False):
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=10)
        h = self.entetes() if headers is None else headers
        c.request(method, path, json.dumps(body) if body is not None else None, h)
        r = c.getresponse(); data = r.read(); c.close()
        if raw:
            return r.status, data, dict(r.getheaders())
        try:
            return r.status, json.loads(data or b'{}')
        except ValueError:
            return r.status, {}

    # -- accès privé : anonyme, agent, autre compte, propriétaire
    def test_anonyme_refuse(self):
        self.assertEqual(self.call('GET', '/api/gonaphone/etat', headers={'X-Gona': '1'})[0], 401)
        self.assertEqual(self.call('GET', '/gonaphone', headers={})[0], 401)
        self.assertEqual(self.call('GET', '/api/gonaphone/ecran?session=' + S_A, headers={'X-Gona': '1'})[0], 401)

    def test_jeton_de_service_refuse(self):
        agent = {'X-MC-Token': 'fixture-token', 'X-Gona': '1', 'Content-Type': 'application/json',
                 'Sec-Fetch-Site': 'same-origin', 'X-Gona-Session': S_A, 'Origin': 'http://' + self.hote}
        self.assertEqual(self.call('GET', '/api/gonaphone/etat', headers=agent)[0], 403)
        self.assertEqual(self.call('POST', '/api/gonaphone/tactile', {'action': 'tap', 'x': 1, 'y': 1}, headers=agent)[0], 403)
        self.assertEqual(self.call('GET', '/gonaphone', headers=agent)[0], 403)

    def test_autre_compte_access_refuse(self):
        tiers = {'X-Gona-Access': 'secret-access', 'X-Auth-User': 'laura', 'X-Gona': '1',
                 'Content-Type': 'application/json', 'Origin': 'http://' + self.hote, 'Sec-Fetch-Site': 'same-origin'}
        self.assertEqual(self.call('GET', '/api/gonaphone/etat', headers=tiers)[0], 403)
        self.assertEqual(self.call('POST', '/api/gonaphone/tactile', {'action': 'tap', 'x': 1, 'y': 1}, headers=tiers)[0], 403)

    def test_proprietaire_access_autorise(self):
        proprio = {'X-Gona-Access': 'secret-access', 'X-Auth-User': 'Thibaud', 'X-Gona': '1',
                   'Content-Type': 'application/json', 'Origin': 'http://' + self.hote, 'Sec-Fetch-Site': 'same-origin',
                   'X-Gona-Session': S_A}
        code, d = self.call('GET', '/api/gonaphone/etat', headers=proprio)
        self.assertEqual(code, 200)
        self.assertTrue(d['pret'])
        self.assertEqual(d['serie'], 'emulator-5580')

    def test_module_desactive_404(self):
        with patch.object(server, 'GP', None):
            self.assertEqual(self.call('GET', '/api/gonaphone/etat')[0], 404)
            self.assertEqual(self.call('POST', '/api/gonaphone/tactile', {'action': 'tap', 'x': 1, 'y': 1})[0], 404)
            self.assertEqual(self.call('GET', '/gonaphone')[0], 404)
            self.assertFalse(self.call('GET', '/api/me')[1].get('gonaphone'))

    def test_me_declare_gonaphone(self):
        self.assertTrue(self.call('GET', '/api/me')[1].get('gonaphone'))

    # -- navigation et CSRF
    def test_marqueur_absent_refuse(self):
        h = dict(self.entetes(), **{'X-Gona': ''})
        self.assertEqual(self.call('POST', '/api/gonaphone/tactile', {'action': 'tap', 'x': 1, 'y': 1}, headers=h)[0], 400)

    def test_origine_etrangere_refusee(self):
        h = dict(self.entetes(), Origin='https://example.org')
        self.assertEqual(self.call('POST', '/api/gonaphone/tactile', {'action': 'tap', 'x': 1, 'y': 1}, headers=h)[0], 403)

    def test_origine_absente_refusee(self):
        h = dict(self.entetes()); h.pop('Origin')
        self.assertEqual(self.call('POST', '/api/gonaphone/prendre', {}, headers=h)[0], 403)

    def test_mauvaise_requete_site_refusee(self):
        h = dict(self.entetes(), **{'Sec-Fetch-Site': 'cross-site'})
        self.assertEqual(self.call('GET', '/api/gonaphone/etat', headers=h)[0], 403)

    # -- parcours réel : écran, appui, touches, prise exclusive entre deux sessions
    def test_parcours_complet(self):
        code, png, h = self.call('GET', '/api/gonaphone/ecran?session=' + S_A, raw=True)
        self.assertEqual(code, 200)
        self.assertTrue(png.startswith(b'\x89PNG'))
        self.assertEqual(h.get('Content-Type'), 'image/png')
        self.assertEqual(h.get('Cache-Control'), 'no-store')
        self.assertEqual(self.call('POST', '/api/gonaphone/tactile', {'action': 'tap', 'x': 500, 'y': 900})[0], 200)
        self.assertEqual(self.call('POST', '/api/gonaphone/touche', {'touche': 'retour'})[0], 200)
        # une autre session (autre onglet, autre appareil) est refusée tant que la première tient l'appareil
        code, d = self.call('GET', '/api/gonaphone/ecran?session=' + S_B)
        self.assertEqual(code, 409)
        self.assertIn('autre session', d['error'])
        autre = self.entetes(S_B)
        self.assertEqual(self.call('POST', '/api/gonaphone/tactile', {'action': 'tap', 'x': 1, 'y': 1}, headers=autre)[0], 409)
        # libération par la session qui tient l'appareil
        self.assertEqual(self.call('POST', '/api/gonaphone/liberer', {})[0], 200)
        self.assertEqual(self.call('GET', '/api/gonaphone/ecran?session=' + S_B, raw=True)[0], 200)
        self.assertIn(['shell', 'input', 'keyevent', '4'], self.adb.appels)

    def test_reprise_explicite_par_le_proprietaire(self):
        self.assertEqual(self.call('GET', '/api/gonaphone/ecran?session=' + S_A, raw=True)[0], 200)
        autre = self.entetes(S_B)
        self.assertEqual(self.call('POST', '/api/gonaphone/prendre', {}, headers=autre)[0], 409)
        self.assertEqual(self.call('GET', '/api/gonaphone/ecran?session=' + S_B)[0], 409)
        self.assertEqual(self.call('POST', '/api/gonaphone/prendre', {'force': True}, headers=autre)[0], 200)
        self.assertEqual(self.call('GET', '/api/gonaphone/ecran?session=' + S_B, raw=True)[0], 200)
        self.assertEqual(self.call('GET', '/api/gonaphone/ecran?session=' + S_A)[0], 409)

    def test_operation_inconnue_404(self):
        self.assertEqual(self.call('POST', '/api/gonaphone/shell', {'cmd': 'id'})[0], 404)
        self.assertEqual(self.call('GET', '/api/gonaphone/shell')[0], 404)

    def test_page_privee(self):
        code, page, h = self.call('GET', '/gonaphone', raw=True)
        self.assertEqual(code, 200)
        self.assertIn('GONA Phone', page.decode('utf-8'))
        self.assertIn("frame-ancestors 'self'", h.get('Content-Security-Policy', ''))
        self.assertIn('no-store', h.get('Cache-Control', ''))
        code, js, _ = self.call('GET', '/gonaphone-ui.js', raw=True)
        self.assertEqual(code, 200)
        self.assertNotIn(b'innerHTML', js)

    def test_pas_de_journalisation_du_contenu(self):
        # aucune capture n'est écrite sur disque, aucun fichier png dans le dossier de données
        self.call('GET', '/api/gonaphone/ecran?session=' + S_A, raw=True)
        self.assertEqual([p for p in Path(self.tmp.name).rglob('*.png')], [])


if __name__ == '__main__':
    unittest.main()
