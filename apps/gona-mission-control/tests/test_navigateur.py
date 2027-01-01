"""Navigateur partagé : filtre réseau, accès réservé, règle de la main, secrets. Les essais avec un vrai Chrome sont
ignorés si Chrome ou Xvfb manque."""
import base64
import http.client
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_marche import server  # même montage (jeton de test) que les autres essais HTTP
import navigateur
import navigateur_filtre as F
import navigateur_service as S
import navigateur_banc as banc

VRAI = os.path.exists(S.CHROME) and shutil.which('Xvfb')


class Filtre(unittest.TestCase):
    def test_adresses_internes(self):
        for ip in ('127.0.0.1', '10.68.100.1', '192.168.68.66', '172.16.0.1', '169.254.169.254', '100.64.0.1', '0.0.0.0', '224.0.0.1', '255.255.255.255',
                   '::1', '::', 'fe80::1%eth0', 'fd00::1', '::ffff:127.0.0.1', '64:ff9b::7f00:1', '2002:7f00:1::', '::127.0.0.1', 'ff02::1', 'fec0::1', '212.27.38.253', 'x'):
            self.assertFalse(F.publique(ip), ip)
        for ip in ('1.1.1.1', '2606:4700:4700::1111'):
            self.assertTrue(F.publique(ip), ip)
        with patch.object(F, '_prefixes_locaux', return_value=[F.ipaddress.ip_network('2606:4700:4700::/56')]):
            self.assertFalse(F.publique('2606:4700:4700::1111'))

    def test_resolution(self):
        for h, p in (('localhost', 80), ('LOCALHOST.', 80), ('nas.local', 80), ('gona.arpagona.com', 443), ('Atlas.arpagona.com.', 443), ('127.1', 80), ('2130706433', 80),
                     ('0x7f.1', 80), ('[::1]', 80), ('1.1.1.1', 22), ('1.1.1.1', 8710), ('', 80)):
            with self.assertRaises(F.Refus, msg=h):
                F.resoudre(h, p)
        mixte = [(2, 1, 6, '', ('1.1.1.1', 80)), (2, 1, 6, '', ('192.168.1.1', 80))]
        with patch.object(F.socket, 'getaddrinfo', return_value=mixte), self.assertRaises(F.Refus):
            F.resoudre('piege.example', 80)

    def test_adresse_tapee(self):
        for t in ('file:///etc/passwd', 'chrome://settings', 'javascript:alert(1)', 'data:text/html,x', 'view-source:https://a.fr', 'about:config', 'ftp://a.fr',
                  'https://u:p@a.fr', 'http://', '', 'a\nb', 'chrome-extension://x/y', 'FILE:///x'):
            with self.assertRaises(S.NavErreur, msg=t):
                S.adresse(t)
        self.assertEqual(S.adresse('exemple.fr'), 'https://exemple.fr')
        self.assertEqual(S.adresse('exemple.fr:8080/a?b'), 'https://exemple.fr:8080/a?b')
        self.assertTrue(S.adresse('météo à Bordeaux').startswith('https://duckduckgo.com/?q=m%C3%A9t'))


class ConnexionGoogle(unittest.TestCase):
    def test_pages_reconnues(self):
        a = 'https://accounts.google.com'
        for u, r in ((a + '/v3/signin/rejected?rrk=46', 'refusee'), (a + '/v3/signin/identifier?x=1', 'requise'), (a + '/ServiceLogin?continue=x', 'requise'),
                     (a + '/signin/oauth/consent?x', ''), (a + '/Logout', ''), ('https://accounts.google.com.mechant.fr/v3/signin/rejected', ''),
                     ('http://accounts.google.com/v3/signin/rejected', ''), ('https://exemple.fr/?u=' + a + '/signin/rejected', ''), ('', ''), ('https://[', '')):
            self.assertEqual(S.connexion_google(u), r, u)

    def test_retour_seulement_vers_google(self):
        a, compte = 'https://accounts.google.com/v3/signin/rejected?continue=', 'https://myaccount.google.com/'
        self.assertEqual(S.apres_connexion(a + S.quote('https://business.google.com/locations?a=b', safe='')), 'https://business.google.com/locations?a=b')
        for c in ('', 'https://mechant.fr/', 'https://google.com.mechant.fr/', 'https://google.com@mechant.fr/', 'http://google.com/', 'https://accounts.google.com/x', 'https://['):
            self.assertEqual(S.apres_connexion(a + S.quote(c, safe='')), compte, c)

    def test_sans_session_graphique(self):
        with patch.object(S.subprocess, 'run') as r:
            r.return_value.stdout = 'WAYLAND_DISPLAY=wayland-absent\nDISPLAY=:0\n'
            with self.assertRaises(S.NavErreur) as c:
                S.bureau()
        self.assertEqual(c.exception.code, 'bureau')


class Proxy(unittest.TestCase):
    def test_requetes_ambigues_refusees(self):
        recu = []

        def resolveur(h, p):
            recu.append(h); raise F.Refus('non')
        f = F.Filtre(resolveur)
        try:
            for e in (b'Content-Length: 3\r\nContent-Length: 5', b'Content-Length: -5', b'Content-Length: +5', b'Content-Length : 5', b'X: a\r\n b: c', b'X: a\nY: b', b'sans-deux-points', b'Transfer-Encoding: chunked'):
                s = F.socket.create_connection(('127.0.0.1', f.port)); s.sendall(b'POST http://a.example/ HTTP/1.1\r\n' + e + b'\r\n\r\nabc')
                self.assertRegex(s.recv(100), rb'^HTTP/1.1 4(00|11|03)', e); s.close()
            s = F.socket.create_connection(('127.0.0.1', f.port)); s.sendall(b'GET http://a.example/ HTTP/1.1\nX: y\r\n\r\n')
            self.assertRegex(s.recv(100), rb'^HTTP/1.1 400'); s.close()
        finally:
            f.shutdown(); f.server_close()


HUMAIN = {'Cookie': 'gona_mc=cookie-essai', 'X-Gona': '1', 'Content-Type': 'application/json'}
AGENT = {'X-MC-Token': 'jeton-essai', 'X-Gona': '1', 'Content-Type': 'application/json'}


class Faux:
    """Service factice : note les appels reçus."""
    def __init__(self):
        self.appels = []

    def humain(self, op, b):
        self.appels.append(('humain', op)); return {'ok': True}

    def agent(self, b):
        self.appels.append(('agent', b.get('op'))); return {'ok': True}

    def deposer(self, cle, nom, flux, n):
        self.appels.append(('fichier', nom, flux.read(n))); return {'ok': True}

    def regarder(self, emettre):
        emettre({'type': 'etat'})


class Acces(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.faux = Faux()
        self.srv = S.servir(self.faux, self.d + '/s'); threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler); threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.p = [patch.object(server, 'TOKEN', 'jeton-essai'), patch.object(server, 'COOKIE', 'cookie-essai'), patch.object(server, 'ACCESS_SECRET', 'secret-access'),
                  patch.object(server, 'BRIDGE_KEY', b'k' * 32), patch.object(server.config, 'BRIDGE_LOGINS', {'thibaud', 'mael'}),
                  patch.object(navigateur, 'ACTIF', True), patch.object(navigateur, 'SOCKET', self.d + '/s'),
                  patch.object(navigateur, 'PROPRIETAIRES', {'thibaud', 'contact@arpagona.com'})]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()
        for s in (self.http, self.srv):
            s.shutdown(); s.server_close()
        shutil.rmtree(self.d)

    def call(self, m, op, h, corps='{}', origine=True):
        c = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=10)
        h = dict(h)
        if m == 'POST' and origine and 'X-MC-Token' not in h:
            h.setdefault('Origin', 'http://127.0.0.1:%d' % self.http.server_port)
        c.request(m, '/api/navigateur/' + op, corps if m == 'POST' else None, h)
        r = c.getresponse(); d = r.read(); c.close()
        return r.status, d

    def test_chaque_route_refuse_les_autres(self):
        pont = lambda login: {'Cookie': 'gona_bridge=' + server.bridge_token.issue(b'k' * 32, login, 60), 'X-Gona': '1'}
        acces = lambda qui: {'X-Gona-Access': 'secret-access', 'X-Auth-User': qui, 'X-Gona': '1'}
        autres = [({'X-Gona': '1'}, 401), (acces('mael@arpagona.com'), 403), (acces('laura'), 403), (pont('mael'), 403),
                  (dict(acces('mael@arpagona.com'), Cookie=HUMAIN['Cookie']), 403), (dict(pont('mael'), Cookie=pont('mael')['Cookie'] + '; ' + HUMAIN['Cookie']), 403), (dict(acces('mael@arpagona.com'), **{'X-MC-Token': 'jeton-essai'}), 403),
                  (dict(acces('contact@arpagona.com'), **{'X-MC-Token': 'jeton-essai'}), 403), ({'X-Auth-User': 'thibaud', 'X-Gona': '1'}, 401)]
        for h, code in autres:
            self.assertEqual(self.call('GET', 'flux', h)[0], code, h)
            for op in sorted(navigateur.OPS) + ['fichier', 'agent', 'inconnu']:
                self.assertEqual(self.call('POST', op, h)[0], code, (op, h))
        self.assertEqual(self.faux.appels, [])
        for h in (HUMAIN, pont('thibaud'), acces('Contact@arpagona.com')):
            self.assertEqual(self.call('POST', 'rendre', h)[0], 200)
            self.assertIn(b'"etat"', self.call('GET', 'flux', h)[1])

    def test_roles_separes(self):
        self.assertEqual(self.call('POST', 'agent', AGENT, '{"op":"etat"}')[0], 200)
        for op in sorted(navigateur.OPS) + ['fichier']:
            self.assertEqual(self.call('POST', op, AGENT)[0], 403, op)     # GONA ne peut ni rendre la main à la place de Thibaud, ni voir le flux
        self.assertEqual(self.call('GET', 'flux', AGENT)[0], 403)
        self.assertEqual(self.call('POST', 'agent', HUMAIN)[0], 403)
        self.assertEqual(self.faux.appels, [('agent', 'etat')])

    def test_origine_et_csrf(self):
        for h, o in ((dict(HUMAIN, Origin='https://mechant.example'), True), (HUMAIN, False), (dict(HUMAIN, **{'Sec-Fetch-Site': 'cross-site'}), True)):
            self.assertEqual(self.call('POST', 'entree', h, origine=o)[0], 403)
        self.assertEqual(self.call('POST', 'entree', {'Cookie': HUMAIN['Cookie']})[0], 400)
        self.assertEqual(self.call('GET', 'flux', dict(HUMAIN, **{'Sec-Fetch-Site': 'cross-site'}))[0], 403)
        self.assertEqual(self.faux.appels, [])

    def test_interrupteur(self):
        with patch.object(navigateur, 'ACTIF', False):
            self.assertEqual(self.call('POST', 'entree', HUMAIN)[0], 404)
            self.assertEqual(self.call('GET', 'flux', HUMAIN)[0], 404)
            self.assertEqual(self.call('POST', 'agent', AGENT)[0], 404)

    def test_service_arrete(self):
        with patch.object(navigateur, 'SOCKET', self.d + '/absent'):
            self.assertEqual(self.call('POST', 'entree', HUMAIN)[0], 502)
            self.assertEqual(self.call('GET', 'flux', HUMAIN)[0], 502)

    def test_fichier(self):
        self.assertEqual(self.call('POST', 'fichier', dict(HUMAIN, **{'X-Cle': 'ab', 'X-Filename': 'caf%C3%A9.txt'}), 'corps')[0], 200)
        self.assertEqual(self.faux.appels, [('fichier', 'café.txt', b'corps')])

    def test_socket_privee(self):
        self.assertEqual(os.stat(self.d + '/s').st_mode & 0o777, 0o600)


@unittest.skipUnless(VRAI, 'Chrome ou Xvfb absent')
class VraiChrome(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(); cls.page, cls.res = banc.demarrer()
        cls.nav = S.Navigateur(cls.d + '/p', cls.res, 3600)
        for essai in range(3):        # runner chargé : Chrome peut tarder à répondre, 2 reprises puis échec
            try:
                cls.nav.demarrer()
                break
            except S.NavErreur:
                if essai == 2:
                    raise
                time.sleep(2)

    @classmethod
    def tearDownClass(cls):
        cls.nav.arreter(); cls.nav.filtre.shutdown(); cls.page.shutdown(); shutil.rmtree(cls.d, ignore_errors=True)

    def setUp(self):
        self.nav.humain('rendre', {})
        self.nav.revoir = False
        for essai in range(2):        # runner chargé : la page d'essai peut tarder ; 25 s puis une 2e ouverture avant échec
            try:
                self.nav.agent({'op': 'ouvrir', 'url': 'http://essai.test/'})
                self.attendre(lambda: 'Formulaire' in self.lire()['titre'], 25 if essai == 0 else 10)
                return
            except (AssertionError, S.NavErreur):
                if essai == 1:
                    raise

    def attendre(self, f, s=10):
        fin = time.monotonic() + s
        while True:
            try:
                r = f()
                if r:
                    return r
            except S.NavErreur:
                pass
            if time.monotonic() > fin:
                self.fail('délai dépassé')
            time.sleep(.1)

    def lire(self):
        return self.nav.agent({'op': 'lire'})['page']

    def ref(self, nom):
        return next(e['ref'] for e in self.lire()['elements'] if e['nom'] == nom)

    def js(self, x):
        cdp, o = self.nav._pret()
        return cdp.cmd('Runtime.evaluate', {'expression': x, 'returnByValue': True}, o['sid'])['result'].get('value')

    def geste(self, *ev):
        return self.nav.humain('entree', {'tid': self.nav.actif, 'ev': list(ev)})

    def centre(self, i):
        x, y = self.js('(()=>{let e=document.getElementById(%r);e.scrollIntoView({block:"center"});let r=e.getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]})()' % i)
        return {'x': x, 'y': y}

    def clic(self, i):
        p = self.centre(i)
        self.geste(dict(p, t='d'), dict(p, t='u'))

    def test_gona_remplit_et_thibaud_bloque(self):
        r = self.nav.agent({'op': 'remplir', 'ref': self.ref('Nom'), 'texte': 'Où ça ? Œuvre, 12 €'})
        self.assertTrue(r['conforme'])
        self.assertEqual(self.js('nom.value'), 'Où ça ? Œuvre, 12 €')
        ville, erreurs = self.ref('Ville'), []

        def longue():
            try:
                self.nav.agent({'op': 'remplir', 'ref': ville, 'texte': 'g' * 5000})
            except S.NavErreur as e:
                erreurs.append(e.code)
        t = threading.Thread(target=longue); t.start()
        self.attendre(lambda: len(self.js('ville.value')) > 20)
        self.geste({'t': 't', 'v': 'T'}); t.join(5)
        self.assertEqual(erreurs, ['main_thibaud'])
        time.sleep(.2); v = self.js('ville.value')
        self.assertRegex(v, r'^g+T$')                       # rien de GONA après la frappe de Thibaud
        self.assertLess(len(v), 5000)
        for op in ({'op': 'lire'}, {'op': 'capture'}, {'op': 'cliquer', 'ref': 1}, {'op': 'touche', 'touche': 'Enter'}, {'op': 'ouvrir', 'url': 'http://essai.test/'},
                   {'op': 'defiler'}, {'op': 'onglet', 'sous': 'nouveau'}, {'op': 'nav', 'sens': 'recharger'}, {'op': 'remplir', 'ref': ville, 'texte': 'x'}):
            with self.assertRaises(S.MainPrise, msg=op):
                self.nav.agent(op)
        self.assertEqual(self.js('ville.value'), v)
        self.nav.humain('rendre', {})
        with self.assertRaises(S.NavErreur) as c:           # numéros d'avant la prise de main : relire d'abord
            self.nav.agent({'op': 'cliquer', 'ref': ville})
        self.assertEqual(c.exception.code, 'relire')
        self.assertTrue(self.nav.agent({'op': 'remplir', 'ref': self.ref('Ville'), 'texte': 'Pau'})['conforme'])
        self.nav.agent({'op': 'choisir', 'ref': self.ref('Pays'), 'texte': 'France'})
        self.nav.agent({'op': 'cliquer', 'ref': self.ref('Valider')})
        self.attendre(lambda: 'de Pau, France' in self.lire()['texte'])

    def test_survol_ne_prend_pas_la_main(self):
        self.geste({'t': 'm', 'x': 10, 'y': 10})
        self.assertEqual(self.nav.main, 'gona')

    def test_mot_de_passe_jamais_rendu(self):
        secret = 'Zebre-Violet-42'
        with self.assertRaises(S.NavErreur) as c:
            self.nav.agent({'op': 'remplir', 'ref': self.ref('Mot de passe'), 'texte': 'x'})
        self.assertEqual(c.exception.code, 'secret')
        self.clic('mdp')
        self.attendre(lambda: self.nav.etat()['focus']['secret'])
        self.geste({'t': 't', 'v': secret})
        self.attendre(lambda: self.js('mdp.value') == secret)
        self.assertNotIn(secret, json.dumps(self.nav.etat()) + json.dumps(self.nav.etat(True)))
        self.js('mdp.type="text"; res.textContent="echo "+mdp.value; ville.value=mdp.value; document.title=mdp.value; 1')      # « afficher » puis recopie par la page
        self.nav.humain('rendre', {})
        p = self.nav.agent({'op': 'lire'})
        self.assertNotIn(secret, json.dumps([p, self.nav.agent({'op': 'etat'})], ensure_ascii=False))
        self.assertIn('masque', p); self.assertEqual(p['page']['texte'], '')
        champ = next(e for e in p['page']['elements'] if e['nom'] == 'Mot de passe')
        self.assertEqual((champ.get('secret'), champ.get('rempli'), 'valeur' in champ), (True, True, False))
        with self.assertRaises(S.NavErreur) as c:
            self.nav.agent({'op': 'capture'})
        self.assertEqual(c.exception.code, 'secret')
        self.js('mdp.value=""; ville.value=""; 1')                 # champ vidé : la page redevient lisible, l'écho reste effacé
        p = self.nav.agent({'op': 'lire'})
        self.assertIn('Formulaire', p['page']['texte']); self.assertIn('echo •••', p['page']['texte'])
        with self.nav.saisie:
            self.nav._js('__gona.masquer(%s)' % json.dumps([secret.lower()]))
            self.assertEqual(self.js('[getComputedStyle(mdp).opacity,getComputedStyle(res).opacity,getComputedStyle(nom).opacity].join()'), '0,0,1')
            self.nav._js('__gona.demasquer()')
        self.assertTrue(self.nav.agent({'op': 'capture'})['jpeg'])
        self.assertEqual(self.js('getComputedStyle(mdp).opacity'), '1')

    # ---- défauts trouvés au contrôle de sécurité indépendant ----
    def aller(self, chemin):
        self.nav.humain('rendre', {}); self.nav.revoir = False
        self.nav.agent({'op': 'ouvrir', 'url': 'http://essai.test' + chemin})

    def taper_secret(self, secret, viser='mdp.focus()', lu='mdp.value'):
        self.attendre(lambda: self.js(viser + ';document.hasFocus()'))
        time.sleep(.15); self.geste({'t': 't', 'v': secret})
        if lu:
            self.attendre(lambda: self.js(lu) == secret)
        time.sleep(.15)

    def tout_ce_que_gona_voit(self):
        self.nav.humain('rendre', {})
        vu = [self.nav.agent({'op': 'etat'})]
        try:
            vu.append(self.nav.agent({'op': 'lire'}))
        except S.NavErreur as e:
            vu.append(str(e))
        return json.dumps(vu + [self.nav.agent({'op': 'etat'})], ensure_ascii=False).lower()

    def test_fuite_adresse_page_suivante_et_disque(self):
        for secret in ('Zèbre Violet+42', 'x7q'):
            self.aller('/get'); self.taper_secret(secret); self.geste({'t': 'k', 'k': 'Enter'})
            self.attendre(lambda: self.js('location.pathname') == '/affiche' and self.js('document.title') == secret)
            time.sleep(.3); vu = self.tout_ce_que_gona_voit()
            for forme in (secret, S.quote(secret), S.quote_plus(secret)):
                self.assertNotIn(forme.lower(), vu)
            self.assertIn('recu •••', vu)
        self.nav.arreter()
        for p in Path(self.d, 'p').rglob('*'):
            if p.is_file():
                d = p.read_bytes().lower()
                self.assertFalse([p for f in ('violet+42', 'violet%2b42', 'mdp=x7q') if f.encode() in d or f.encode('utf-16-le') in d], p)
        self.nav.demarrer()

    def test_fuite_valeur_transformee(self):
        self.aller('/transforme'); self.taper_secret('Zebre-Violet-42')
        vu = self.tout_ce_que_gona_voit()
        self.assertNotIn('zebre-violet-42', vu)
        self.assertNotIn('24-teloiv', json.dumps(self.nav.agent({'op': 'lire'})).lower())

    def test_fuite_dialogue(self):
        self.aller('/dialogue'); self.taper_secret('Zebre-Violet-42'); self.geste({'t': 'k', 'k': 'Enter'})
        self.attendre(lambda: self.nav.etat()['dialogue'])
        vu = self.tout_ce_que_gona_voit()
        self.nav.humain('dialogue', {'ok': False})
        self.assertNotIn('zebre', vu); self.assertIn('prompt', vu)

    def test_fuite_code_non_declare(self):
        self.aller('/code')
        e = {x['nom']: x for x in self.attendre(lambda: self.lire()['elements'])}
        self.assertTrue(all(e[n].get('secret') for n in ('Code secret', 'Code confidentiel', 'Code'))); self.assertFalse(e['Code postal'].get('secret'))
        with self.assertRaises(S.NavErreur):
            self.nav.agent({'op': 'remplir', 'ref': e['Code secret']['ref'], 'texte': 'x'})

    def test_fuite_cadre_et_composant_ferme(self):
        self.aller('/cadre'); self.attendre(lambda: self.js('!!f.contentDocument.getElementById("mdp")'))
        self.taper_secret('Zebre-Violet-42', 'f.contentWindow.focus();f.contentDocument.getElementById("mdp").focus()', 'res.textContent')
        self.assertNotIn('zebre', self.tout_ce_que_gona_voit())
        self.aller('/ferme'); self.taper_secret('Girafe-Bleue-77', 'viser()', 'res.textContent')
        self.assertNotIn('girafe', self.tout_ce_que_gona_voit())
        with self.assertRaises(S.NavErreur):
            self.nav.agent({'op': 'capture'})

    def test_gona_ne_derape_pas_dans_un_autre_champ(self):
        self.aller('/avance'); self.attendre(lambda: self.lire()['titre'] == 'Avance')
        with self.assertRaises(S.NavErreur) as c:
            self.nav.agent({'op': 'remplir', 'ref': self.ref('A'), 'texte': 'bonjour'})
        self.assertEqual((c.exception.code, self.js('a.value'), self.js('b.value')), ('element', 'b', ''))

    def test_deux_ordres_de_gona_ne_se_melangent_pas(self):
        n, v = self.ref('Nom'), None
        e = {x['nom']: x['ref'] for x in self.lire()['elements']}
        with self.assertRaises(S.NavErreur):                       # numéro d'une lecture précédente
            self.nav.agent({'op': 'cliquer', 'ref': n})
        r = []
        ts = [threading.Thread(target=lambda a=a, t=t: r.append(self.nav.agent({'op': 'remplir', 'ref': e[a], 'texte': t})['conforme'])) for a, t in (('Nom', 'a' * 80), ('Ville', 'z' * 80))]
        [t.start() for t in ts]; [t.join(30) for t in ts]
        self.assertEqual((r, self.js('nom.value'), self.js('ville.value')), ([True, True], 'a' * 80, 'z' * 80))

    def test_prise_de_main_au_milieu_d_un_geste(self):
        ref, js, apres = self.ref('Nom'), self.nav._js, []
        souris, touche = self.nav._souris, self.nav._touche

        def espion(etape):
            def f(x, *a, **k):
                r = js(x, *a, **k)
                if x.startswith('__gona.' + etape):
                    self.nav.prendre()
                return r
            return f
        for etape in ('cible', 'vise', 'toutSelectionner'):
            self.nav.humain('rendre', {}); ref = self.ref('Nom')
            with patch.object(self.nav, '_js', espion(etape)), \
                    patch.object(self.nav, '_souris', lambda *a, **k: (apres.append(a) if self.nav.main == 'thibaud' else None, souris(*a, **k))), \
                    patch.object(self.nav, '_touche', lambda *a, **k: (apres.append(a) if self.nav.main == 'thibaud' else None, touche(*a, **k))):
                with self.assertRaises(S.MainPrise, msg=etape):
                    self.nav.agent({'op': 'remplir', 'ref': ref, 'texte': 'X'})
        self.assertEqual((apres, self.js('nom.value')), ([], ''))

    def test_image_intacte_malgre_un_secret_court(self):
        with patch.dict(self.nav.secrets, {('x', 0, i): c for i, c in enumerate(('AAA', 'a', '/9j'))}):
            d = base64.b64decode(self.nav.agent({'op': 'capture'})['jpeg'], validate=True)
        self.assertEqual((d[:2], d[-2:]), (b'\xff\xd8', b'\xff\xd9'))

    def test_lecture_ratee_ne_vaut_pas_lecture(self):
        self.nav.humain('prendre', {}); self.nav.humain('rendre', {})
        with patch.object(self.nav, '_js', side_effect=S.NavErreur('x', 409, 'page')), self.assertRaises(S.NavErreur):
            self.nav.agent({'op': 'lire'})
        with self.assertRaises(S.NavErreur) as c:
            self.nav.agent({'op': 'nav', 'sens': 'recharger'})
        self.assertEqual(c.exception.code, 'relire')

    def test_relire_apres_avoir_recupere_la_main(self):
        self.nav.humain('prendre', {}); self.nav.humain('rendre', {})
        for o in ({'op': 'ouvrir', 'url': 'http://essai.test/simple'}, {'op': 'nav', 'sens': 'recharger'}, {'op': 'onglet', 'sous': 'nouveau'}, {'op': 'dialogue', 'ok': True}):
            with self.assertRaises(S.NavErreur) as c:
                self.nav.agent(o)
            self.assertEqual(c.exception.code, 'relire')
        self.nav.agent({'op': 'capture'})                          # une image ne remplace pas la lecture
        with self.assertRaises(S.NavErreur):
            self.nav.agent({'op': 'ouvrir', 'url': 'http://essai.test/simple'})
        self.lire(); self.assertTrue(self.nav.agent({'op': 'ouvrir', 'url': 'http://essai.test/simple'})['ok'])

    def test_aucun_envoi_de_gona_apres_prendre(self):
        """Course réelle : dès que `prendre` est revenu, plus aucun message de GONA n'entre dans le tube de Chrome."""
        cdp = self.nav.cdp; ecrire, envois = cdp._ecrire, []
        with patch.object(cdp, '_ecrire', lambda m, p, s, q: (envois.append((time.perf_counter(), m)), ecrire(m, p, s, q))[1]):
            for i in range(25):
                self.nav.humain('rendre', {}); e = {x['nom']: x['ref'] for x in self.lire()['elements']}
                o = [{'op': 'remplir', 'ref': e['Nom'], 'texte': 'a' * 200}, {'op': 'cliquer', 'ref': e['Valider']}, {'op': 'choisir', 'ref': e['Pays'], 'texte': 'France'}][i % 3]

                def agir():
                    try:
                        self.nav.agent(o)
                    except S.NavErreur:
                        pass
                t = threading.Thread(target=agir); t.start(); time.sleep(.0004 * i)
                self.nav.prendre(); t0 = time.perf_counter(); t.join(10)
                self.assertFalse([m for x, m in envois if x > t0 and m.startswith('Input.')], (i, o['op']))

    def test_dns_lent_ne_bloque_pas_thibaud(self):
        def lent(h, p):
            time.sleep(1.5); return self.nav.filtre.resolveur(h, p)
        with patch.object(self.nav, 'resolveur', lent):
            t = threading.Thread(target=lambda: self.assertRaises(S.MainPrise, self.nav.agent, {'op': 'ouvrir', 'url': 'http://essai.test/simple'})); t.start(); time.sleep(.2)
            t0 = time.monotonic(); self.geste({'t': 'k', 'k': 'Tab'}); self.assertLess(time.monotonic() - t0, .5); t.join(5)
        self.assertEqual(self.js('location.pathname'), '/')

    def test_adresses_internes_bloquees(self):
        port = self.page.server_port; banc.Page.vus.clear()
        for u in ('http://127.0.0.1:%d/interne' % port, 'http://192.168.68.1/', 'file:///etc/passwd', 'chrome://settings', 'https://gona.arpagona.com/'):
            for f in (lambda: self.nav.agent({'op': 'ouvrir', 'url': u}), lambda: self.nav.humain('aller', {'url': u})):
                with self.assertRaises(S.NavErreur, msg=u):
                    f()
            self.nav.humain('rendre', {}); self.nav.revoir = False
        # Le port de la page interne est ouvert exprès : seule l'adresse doit provoquer le refus.
        with patch.object(F, 'PORTS', F.PORTS | {port}):
            self.nav.agent({'op': 'ouvrir', 'url': 'http://essai.test/vers?http://127.0.0.1:%d/interne' % port})
            self.assertIn('/vers?', ' '.join(v[1] for v in banc.Page.vus))
            self.nav.agent({'op': 'ouvrir', 'url': 'http://essai.test/fuite'})
            texte = self.attendre(lambda: (lambda t: t if 'fini' in t else '')(self.lire()['texte']))
        self.assertIn('ice=0', texte)
        self.assertFalse([v for v in banc.Page.vus if v[0] != 'essai.test'], banc.Page.vus)

    def test_liste_alerte_onglet_fichier(self):
        p = self.centre('pays'); self.geste(dict(p, t='d'), dict(p, t='u'))
        self.assertEqual([o['t'] for o in self.nav.etat()['liste']['options']], ['Belgique', 'France'])
        self.nav.humain('choisir', {'i': 1}); self.assertEqual(self.js('pays.value'), 'France')
        self.clic('alerte'); self.attendre(lambda: self.nav.etat()['dialogue'])
        self.assertEqual(self.nav.etat()['dialogue']['texte'], 'Bonjour')
        self.nav.humain('dialogue', {'ok': True}); self.attendre(lambda: not self.nav.etat()['dialogue'])
        self.clic('doc'); f = self.attendre(lambda: self.nav.etat()['fichier'])
        with self.assertRaises(S.NavErreur):
            self.nav.deposer('0' * 16, 'a', io.BytesIO(b'x'), 1)
        self.nav.deposer(f['cle'], '../été.txt', io.BytesIO(b'bonjour'), 7)
        self.attendre(lambda: self.js('res.textContent') == 'fichier .._été.txt 7' or self.js('res.textContent') == 'fichier été.txt 7')
        n = len(self.nav.onglets); self.clic('pop'); self.attendre(lambda: len(self.nav.onglets) == n + 1 and self.nav.etat()['url'].endswith('/simple'))
        self.nav.humain('onglet', {'op': 'fermer', 'id': self.nav.actif}); self.attendre(lambda: len(self.nav.onglets) == n)

    def test_flux_images(self):
        recu = []; fini = threading.Event()

        def emettre(o):
            if fini.is_set():
                raise OSError
            recu.append(o)
        t = threading.Thread(target=lambda: self.assertRaises(OSError, self.nav.regarder, emettre), daemon=True); t.start()
        self.attendre(lambda: any(r and r['type'] == 'image' for r in recu))
        self.assertEqual(recu[0]['type'], 'bonjour')
        fini.set(); self.geste({'t': 'k', 'k': 'Tab'}); t.join(15)
        self.assertFalse(self.nav.spectateurs)

    def test_ouvrir_des_le_demarrage(self):
        # Profil neuf à chaque tour : la page d'accueil de Chrome ne doit pas écraser la première adresse demandée.
        for _ in range(4):
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
                nav = S.Navigateur(d + '/p', self.nav.resolveur, 3600)
                try:
                    nav.demarrer(); nav.agent({'op': 'ouvrir', 'url': 'http://essai.test/simple'})
                    self.attendre(lambda: nav.agent({'op': 'lire'})['page']['titre'] == 'Simple', 5)
                finally:
                    nav.arreter(); nav.filtre.shutdown(); nav.filtre.server_close()

    def test_session_gardee_apres_arret(self):
        self.nav.arreter()
        self.assertFalse(self.nav.etat()['marche'])
        self.nav.demarrer()
        self.attendre(lambda: self.nav.etat()['url'] == 'http://essai.test/')      # onglet rouvert
        self.nav.agent({'op': 'ouvrir', 'url': 'http://essai.test/cookie'})
        self.attendre(lambda: 'session=abc' in self.lire()['texte'])

    def test_connexion_dans_un_chrome_normal(self):
        """Même profil, sans pilotage ; l'onglet garde la session posée dans la fenêtre et retrouve ses pages."""
        ecran = S.Navigateur(self.d + '/ecran', self.nav.resolveur, 3600); ecran.dossier = Path(self.d)
        env = {'DISPLAY': ecran._ecran(), 'XAUTHORITY': self.d + '/xauth'}
        depart = 'http://127.0.0.1:%d/' % self.page.server_port        # pose le cookie session=abc pour 127.0.0.1
        try:
            with patch.object(S, 'bureau', side_effect=S.NavErreur('non', 409, 'bureau')), self.assertRaises(S.NavErreur):
                self.nav.humain('connexion', {})
            self.assertTrue(self.nav.etat()['marche'])                 # refus : rien n'a été fermé
            banc.Page.vus.clear()
            with patch.object(S, 'bureau', return_value=env), patch.object(S, 'CONNEXION_URL', depart), patch.object(S, 'apres_connexion', return_value='http://essai.test/simple'):
                self.nav.humain('connexion', {})
                p = self.nav.fenetre
                self.attendre(lambda: banc.Page.vus, 20)
                options = Path('/proc/%d/cmdline' % p.pid).read_bytes()
                self.assertFalse([x for x in (b'remote-debugging', b'automation', b'headless', b'user-agent') if x in options])
                e = self.nav.etat(); self.assertEqual((e['marche'], e['connexion'], e['main']), (False, 'ouverte', 'thibaud'))
                with self.assertRaises(S.MainPrise):
                    self.nav.agent({'op': 'ouvrir', 'url': 'http://essai.test/'})
                with self.assertRaises(S.NavErreur) as c:
                    self.nav.humain('demarrer', {})
                self.assertEqual(c.exception.code, 'connexion')
                self.nav.humain('connexion_finie', {})             # tout de suite : les cookies ne sont pas encore écrits
                self.assertEqual(self.nav.etat()['connexion'], 'fermeture')
                self.attendre(lambda: self.nav.etat()['url'] == 'http://essai.test/simple', 70)
            self.assertEqual(p.returncode, 0)                          # fermeture propre
            # Chrome rouvre ses onglets : celui de la page d'accueil peut afficher about:blank avant de retrouver son adresse.
            self.attendre(lambda: [o['url'] for o in self.nav.onglets.values()] == ['http://essai.test/', 'http://essai.test/simple'], 15)
            self.assertEqual([o['url'] for o in self.nav.onglets.values()], ['http://essai.test/', 'http://essai.test/simple'])
            self.assertEqual(self.nav.etat()['connexion'], '')
            self.nav.arreter(); self.nav.demarrer()                    # et la session tient au redémarrage
            self.assertIn(('127.0.0.1', 'durable', '1'), [(c['domain'], c['name'], c['value']) for c in self.nav.cdp.cmd('Storage.getCookies')['cookies']])
        finally:
            ecran.xvfb.terminate(); ecran.xvfb.wait(); ecran.filtre.shutdown(); ecran.filtre.server_close()


if __name__ == '__main__':
    unittest.main()
