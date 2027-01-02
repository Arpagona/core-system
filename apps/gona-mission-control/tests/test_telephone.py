"""Espace privé Téléphone : consentements, refus, doublons, rétention, révocation, isolation, parcours HTTP.
Données 100 % fictives, aucun accès réel, aucun réseau sortant."""
import http.client
import json
import os
import re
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
import telephone as T

OWNER = {'Cookie': 'gona_mc=fixture-cookie', 'X-Gona': '1', 'X-Arpagona': '1', 'Content-Type': 'application/json'}
APP = 'appareil-test-0001'
APP2 = 'appareil-test-0002'


class Horloge:
    def __init__(self, t=1_800_000_000):
        self.t = t

    def __call__(self):
        return self.t


def consent(tel, appareil=APP, **k):
    c = {'appareil': appareil, 'partage': False, 'appels': False, 'lieux': False, 'pause': False, 'reponse': False, 'retention_jours': 7}
    c.update(k)
    return tel.consentement(c)


def ev(appareil=APP, **k):
    e = {'appareil': appareil, 'source': 'partage', 'genre': 'rdv', 'resume': 'Rendez-vous dentiste', 'quand': '2027-01-05T10:30',
         'zone': '', 'contact': '', 'cle': 'a' * 24}
    e.update(k)
    return e


class ModuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.h = Horloge()
        self.tel = T.Telephone(self.tmp.name, clock=self.h)

    def tearDown(self):
        self.tmp.cleanup()

    # -- sources désactivées par défaut, consentement distinct
    def test_aucun_appareil_aucune_collecte(self):
        e = self.tel.etat()
        self.assertEqual(e['appareils'], [])
        self.assertEqual(e['propositions'], [])
        with self.assertRaises(T.TelError) as cx:
            self.tel.evenement(ev())
        self.assertEqual(cx.exception.status, 403)

    def test_consentement_distinct_par_source(self):
        consent(self.tel, partage=True)
        self.assertFalse(self.tel.evenement(ev(cle='b' * 24))['doublon'])
        with self.assertRaises(T.TelError) as cx:
            self.tel.evenement(ev(source='appel', genre='appel_manque', cle='c' * 24))
        self.assertEqual(cx.exception.status, 403)
        self.assertIn('appel', cx.exception.message)
        with self.assertRaises(T.TelError) as cx:
            self.tel.evenement(ev(source='lieu', genre='lieu', zone='LAB3D', cle='d' * 24))
        self.assertEqual(cx.exception.message, 'Source non consentie sur ce téléphone : lieu')
        consent(self.tel, partage=True, appels=True)
        self.assertFalse(self.tel.evenement(ev(source='appel', genre='appel_manque', resume='Appel manqué de Nadine', contact='Nadine', quand='', cle='e' * 24))['doublon'])

    def test_notification_source_distincte(self):
        # Nouvelle source « notification » (Google Messages / WhatsApp) : consentement distinct, désactivé par défaut.
        consent(self.tel, partage=True)
        with self.assertRaises(T.TelError) as cx:
            self.tel.evenement(ev(source='notification', resume='RDV dentiste demain', cle='b' * 24))
        self.assertEqual(cx.exception.status, 403)
        self.assertFalse(self.tel.etat()['appareils'][0]['notification'])
        consent(self.tel, notification=True)
        r = self.tel.evenement(ev(source='notification', resume='RDV dentiste demain', cle='b' * 24))
        self.assertFalse(r['doublon'])
        p = self.tel.etat()['propositions'][0]
        self.assertEqual(p['source'], 'notification')
        self.assertTrue(self.tel.etat()['appareils'][0]['notification'])
        # Le consentement de partage seul n'autorise pas une notification.
        consent(self.tel, partage=True, notification=False)
        with self.assertRaises(T.TelError) as cx:
            self.tel.evenement(ev(source='notification', cle='c' * 24))
        self.assertEqual(cx.exception.status, 403)
        # Genre incompatible et contenu interdit (code, lien) refusés comme pour les autres sources.
        consent(self.tel, notification=True)
        with self.assertRaises(T.TelError):
            self.tel.evenement(ev(source='notification', genre='lieu', cle='d' * 24))
        for resume, cle in (('Code de sécurité 483920', 'e' * 24), ('Voir https://exemple.fr/x', 'f' * 24)):
            with self.assertRaises(T.TelError):
                self.tel.evenement(ev(source='notification', resume=resume, cle=cle))
        # Révocation : la source notification est coupée comme les autres.
        self.tel.revoquer({'appareil': APP})
        self.assertFalse(self.tel.etat()['appareils'][0]['notification'])

    def test_pause_refuse_tout(self):
        consent(self.tel, partage=True, pause=True)
        with self.assertRaises(T.TelError) as cx:
            self.tel.evenement(ev())
        self.assertEqual(cx.exception.status, 409)
        self.assertEqual(self.tel.etat()['propositions'], [])

    def test_consentement_valide_strict(self):
        for mauvais in ({'appareil': APP, 'partage': True}, {'appareil': APP, 'partage': 'oui', 'appels': False, 'lieux': False, 'pause': False, 'retention_jours': 7},
                        {'appareil': APP, 'partage': True, 'appels': False, 'lieux': False, 'pause': False, 'retention_jours': 99},
                        {'appareil': APP, 'partage': False, 'appels': False, 'lieux': False, 'pause': False, 'notification': 'oui', 'retention_jours': 7},
                        {'appareil': APP, 'partage': True, 'appels': False, 'lieux': False, 'pause': False, 'retention_jours': 7, 'latitude': 45.0}):
            with self.assertRaises(T.TelError):
                self.tel.consentement(mauvais)
        with self.assertRaises(T.TelError):
            self.tel.consentement({'appareil': 'court', 'partage': True, 'appels': False, 'lieux': False, 'pause': False, 'retention_jours': 7})

    # -- aucun texte brut, aucun numéro, aucun code, aucune coordonnée
    def test_refus_contenu_brut_et_interdits(self):
        consent(self.tel, partage=True, appels=True, lieux=True)
        cas = [
            ev(texte='Salut, je passe à 18h'),                                   # champ interdit : texte brut
            ev(message='contenu du SMS', cle='e' * 24),                          # champ interdit : message
            ev(latitude=45.75, longitude=4.85, cle='f' * 24),                    # coordonnée GPS
            ev(resume='x' * 141, cle='1' * 24),                                  # extrait trop long
            ev(resume='Code secret 483920 à ne pas manquer', cle='2' * 24),      # suite de chiffres (code/numéro)
            ev(resume='Appelle le 0612345678', cle='3' * 24),                    # numéro
            ev(resume='Voir https://exemple.fr/x', cle='4' * 24),                # lien
            ev(resume='<script>alert(1)</script>', cle='5' * 24),                # balise
            ev(resume='ligne\nseconde', cle='6' * 24),                           # caractère de contrôle
            ev(contact='Nadine 0612345678', cle='7' * 24),                       # chiffre dans le contact
            ev(zone='48.8566, 2.3522', cle='8' * 24, source='lieu', genre='lieu') if False else ev(zone='48.8566 2.3522', cle='8' * 24),
            ev(quand='2027-13-40', cle='9' * 24),                                # date impossible
            ev(genre='lieu', cle='a1' * 12),                                     # genre incompatible avec partage
        ]
        for corps in cas:
            with self.assertRaises(T.TelError, msg=str(corps)[:80]) as cx:
                self.tel.evenement(corps)
            self.assertIn(cx.exception.status, (400,))
        self.assertEqual(self.tel.etat()['propositions'], [])

    # -- doublons
    def test_doublon_meme_cle(self):
        consent(self.tel, partage=True)
        a = self.tel.evenement(ev())
        b = self.tel.evenement(ev())
        self.assertFalse(a['doublon'])
        self.assertTrue(b['doublon'])
        self.assertEqual(a['id'], b['id'])
        self.assertEqual(len(self.tel.etat()['propositions']), 1)

    # -- décision explicite : jamais de rappel d'office
    def test_proposition_puis_decision(self):
        consent(self.tel, partage=True)
        pid = self.tel.evenement(ev())['id']
        e = self.tel.etat()
        self.assertEqual(e['rappels'], [])
        self.assertEqual(e['compteurs']['propositions_a_decider'], 1)
        self.tel.action({'id': pid, 'action': 'accepter'})
        e2 = self.tel.etat()
        self.assertEqual(len(e2['rappels']), 1)
        self.assertEqual(e2['rappels'][0]['resume'], 'Rendez-vous dentiste')
        self.assertEqual(e2['rappels'][0]['quand'], '2027-01-05T10:30')
        self.assertEqual(e2['propositions'][0]['etat'], 'acceptee')
        # accepter deux fois ne duplique pas le rappel
        again = self.tel.action({'id': pid, 'action': 'accepter'})
        self.assertTrue(again.get('deja'))
        self.assertEqual(len(self.tel.etat()['rappels']), 1)
        # ignorer puis supprimer
        pid2 = self.tel.evenement(ev(cle='b' * 24, resume='Rappeler le garage'))['id']
        self.tel.action({'id': pid2, 'action': 'ignorer'})
        self.assertNotIn(pid2, [p['id'] for p in self.tel.etat()['propositions']])
        pid3 = self.tel.evenement(ev(cle='c' * 24, resume='Prendre billets'))['id']
        self.tel.action({'id': pid3, 'action': 'supprimer'})
        self.assertNotIn(pid3, [p['id'] for p in self.tel.etat()['propositions']])

    # -- révocation
    def test_revocation_coupe_et_efface(self):
        consent(self.tel, partage=True, appels=True)
        self.tel.evenement(ev())
        self.tel.evenement(ev(source='appel', genre='appel_manque', resume='Appel manqué de Nadine', contact='Nadine', cle='b' * 24, quand=''))
        self.assertEqual(len(self.tel.etat()['propositions']), 2)
        self.tel.revoquer({'appareil': APP})
        e = self.tel.etat()
        self.assertEqual(e['propositions'], [])
        self.assertTrue(e['appareils'][0]['revoque'])
        with self.assertRaises(T.TelError) as cx:
            self.tel.evenement(ev(cle='d' * 24))
        self.assertEqual(cx.exception.status, 403)
        with self.assertRaises(T.TelError) as cx:
            consent(self.tel, partage=True)
        self.assertEqual(cx.exception.status, 403)

    # -- rétention minimale
    def test_retention_efface_au_dela(self):
        consent(self.tel, partage=True, lieux=True, retention_jours=3)
        pid = self.tel.evenement(ev())['id']
        self.tel.action({'id': pid, 'action': 'accepter'})
        self.tel.evenement(ev(source='lieu', genre='lieu', zone='LAB3D', resume='Arrivée LAB3D', cle='b' * 24, quand=''))
        self.assertEqual(len(self.tel.etat()['rappels']), 1)
        self.h.t += 2 * 86400
        self.assertEqual(len(self.tel.etat()['rappels']), 1)
        self.h.t += 2 * 86400   # 4 jours > rétention 3 jours
        e = self.tel.etat()
        self.assertEqual(e['rappels'], [])
        self.assertEqual(e['propositions'], [])
        self.assertEqual(e['lieux'], [])

    # -- zone plutôt que trajet
    def test_lieu_zone_sans_trajet(self):
        consent(self.tel, lieux=True)
        r = self.tel.rappel({'resume': 'Sortir les pièces', 'quand': '', 'zone': 'LAB3D'})
        self.assertEqual(r['ok'], True)
        a = self.tel.evenement(ev(source='lieu', genre='lieu', zone='LAB3D', resume='Arrivée à LAB3D', quand='', cle='b' * 24))
        self.assertEqual([x['resume'] for x in a['afficher']], ['Sortir les pièces'])
        self.tel.evenement(ev(source='lieu', genre='lieu', zone='LAB3D', resume='Arrivée à LAB3D', quand='', cle='c' * 24))
        e = self.tel.etat()
        self.assertEqual(len(e['lieux']), 1, 'un seul état par zone, jamais une trace de trajet')
        self.assertEqual(e['lieux'][0]['zone'], 'LAB3D')
        self.assertNotIn('lat', json.dumps(e))

    # -- isolation entre appareils et champs sensibles absents de la vue
    def test_isolation_et_vue_sans_secret(self):
        consent(self.tel, partage=True, appels=True)
        consent(self.tel, appareil=APP2, lieux=True)
        consent(self.tel, partage=True, pause=False, appareil=APP2)   # le second appareil consent au partage aussi
        self.tel.evenement(ev(cle='a' * 24))
        self.tel.evenement(ev(appareil=APP2, cle='b' * 24, resume='Rappel pour le second'))
        e = self.tel.etat()
        self.assertEqual(len(e['propositions']), 2)
        avec_rappel = [p for p in e['propositions'] if p['resume'] == 'Rappel pour le second'][0]
        self.tel.action({'id': avec_rappel['id'], 'action': 'accepter'})
        n1 = self.tel.a_notifier(APP)
        n2 = self.tel.a_notifier(APP2)
        self.assertEqual(n1['rappels'], [], 'le rappel du second appareil n’est pas poussé vers le premier')
        self.assertEqual([x['resume'] for x in n2['rappels']], ['Rappel pour le second'])
        self.tel.notifie({'id': n2['rappels'][0]['id']})
        self.assertEqual(self.tel.a_notifier(APP2)['rappels'], [], 'un rappel notifié ne se répète pas')
        brut = json.dumps(e)
        self.assertNotIn('"cle"', brut)
        self.assertNotIn(APP, brut, 'identifiant complet d’appareil jamais exposé')
        with self.assertRaises(T.TelError):
            self.tel.a_notifier('inconnu-000000')

    # -- suppression totale depuis le téléphone ou l'espace privé
    def test_purge_totale(self):
        consent(self.tel, partage=True, lieux=True)
        pid = self.tel.evenement(ev())['id']
        self.tel.action({'id': pid, 'action': 'accepter'})
        self.tel.purger_tout({})
        e = self.tel.etat()
        self.assertEqual((e['propositions'], e['rappels'], e['lieux']), ([], [], []))
        self.assertTrue(e['appareils'] and all(not a['partage'] and not a['appels'] and not a['lieux'] and a['pause'] for a in e['appareils']))

    # -- réponses SMS / WhatsApp assistées par GONA (demande explicite du 31/12) : consentement distinct, rien stocké
    def test_reponse_assistee(self):
        vus = []

        def gen(message, canal, intention):
            vus.append((message, canal, intention))
            return "Très belle année à toi !\nOn se voit bientôt ?\n" + "x" * 500 + "\nquatrieme ligne ignoree"
        self.tel.generateur = gen
        consent(self.tel, partage=True)
        with self.assertRaises(T.TelError) as cx:
            self.tel.reponse({'appareil': APP, 'message': 'Bonne année !', 'canal': 'sms', 'intention': 'nouvel an'})
        self.assertEqual(cx.exception.status, 403)
        consent(self.tel, partage=True, reponse=True)
        r = self.tel.reponse({'appareil': APP, 'message': 'Bonne année à toi aussi, rdv le 5 !', 'canal': 'sms', 'intention': 'nouvel an'})
        self.assertTrue(r['ok'])
        self.assertEqual(len(r['brouillons']), 3)
        self.assertEqual(r['brouillons'][0], 'Très belle année à toi !')
        self.assertLessEqual(len(r['brouillons'][2]), 240)
        self.assertEqual(vus[0][1:], ('sms', 'nouvel an'))
        self.assertIn('rdv le 5', vus[0][0])
        brut = self.tel.fichier.read_text(encoding='utf-8')
        self.assertNotIn('Bonne année à toi aussi', brut, 'le message reçu n’est jamais écrit sur disque')
        self.assertNotIn('Très belle année', brut, 'les brouillons ne sont pas conservés')
        # bornes et refus
        for mauvais in ({'appareil': APP, 'message': '', 'canal': 'sms'},
                        {'appareil': APP, 'message': 'x' * 1201, 'canal': 'sms'},
                        {'appareil': APP, 'message': 'ok', 'canal': 'email'},
                        {'appareil': APP, 'message': 'ok', 'canal': 'sms', 'intention': 'y' * 61},
                        {'appareil': APP, 'message': 'ok', 'canal': 'sms', 'texte': 'champ en trop'}):
            with self.assertRaises(T.TelError) as cx:
                self.tel.reponse(mauvais)
            self.assertEqual(cx.exception.status, 400)
        # pause : refusé
        consent(self.tel, partage=True, reponse=True, pause=True)
        with self.assertRaises(T.TelError) as cx:
            self.tel.reponse({'appareil': APP, 'message': 'ok', 'canal': 'whatsapp'})
        self.assertEqual(cx.exception.status, 409)
        # moteur en panne : 503, rien de stocké
        consent(self.tel, partage=True, reponse=True)
        def casse(*a):
            raise RuntimeError('moteur muet')
        self.tel.generateur = casse
        with self.assertRaises(T.TelError) as cx:
            self.tel.reponse({'appareil': APP, 'message': 'secret-ne-doit-pas-rester', 'canal': 'sms'})
        self.assertEqual(cx.exception.status, 503)
        self.assertNotIn('secret-ne-doit-pas-rester', self.tel.fichier.read_text(encoding='utf-8'))
        # moteur absent
        self.tel.generateur = None
        with self.assertRaises(T.TelError) as cx:
            self.tel.reponse({'appareil': APP, 'message': 'ok', 'canal': 'sms'})
        self.assertEqual(cx.exception.status, 503)
        # après révocation
        self.tel.generateur = gen
        self.tel.revoquer({'appareil': APP})
        with self.assertRaises(T.TelError) as cx:
            self.tel.reponse({'appareil': APP, 'message': 'ok', 'canal': 'sms'})
        self.assertEqual(cx.exception.status, 403)

    # -- aucun modèle distant : le module ne parle à personne
    def test_aucun_appel_reseau_ni_modele(self):
        src = Path(__file__).resolve().parents[1].joinpath('telephone.py').read_text(encoding='utf-8')
        for interdit in ('urllib', 'http.client', 'requests', 'socket', 'API.', 'hermes', 'telegram', 'subprocess'):
            self.assertNotIn(interdit, src, interdit)

    # -- interface : aucune injection HTML, contenu reçu traité comme donnée
    def test_interface_sans_injection(self):
        ui = Path(__file__).resolve().parents[1].joinpath('web', 'telephone-ui.js').read_text(encoding='utf-8')
        self.assertNotIn('innerHTML', ui)
        self.assertNotIn('outerHTML', ui)
        self.assertNotIn('insertAdjacentHTML', ui)
        self.assertNotIn('document.write', ui)
        self.assertIsNone(re.search(r'\beval\s*\(', ui))


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tel = T.Telephone(Path(self.tmp.name) / 'data')
        self.patches = [patch.object(server, 'TOKEN', 'fixture-token'), patch.object(server, 'COOKIE', 'fixture-cookie'),
                        patch.object(server, 'TEL', self.tel), patch.object(server, 'TEL_OWNERS', {'thibaud'}),
                        patch.object(server, 'ACCESS_SECRET', 'secret-access')]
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

    def test_acces_prive(self):
        self.assertEqual(self.call('GET', '/api/telephone', headers={})[0], 401)
        self.assertEqual(self.call('GET', '/telephone', headers={'X-Gona': '1'})[0], 401)
        agent = {'X-MC-Token': 'fixture-token', 'X-Gona': '1', 'Content-Type': 'application/json'}
        self.assertEqual(self.call('GET', '/api/telephone', headers=agent)[0], 403)
        tiers = {'X-Gona-Access': 'secret-access', 'X-Auth-User': 'laura', 'X-Gona': '1', 'Content-Type': 'application/json'}
        self.assertEqual(self.call('GET', '/api/telephone', headers=tiers)[0], 403)
        self.assertEqual(self.call('POST', '/api/telephone/evenements', ev(), headers=tiers)[0], 403)
        proprio = dict(tiers, **{'X-Auth-User': 'Thibaud'})
        self.assertEqual(self.call('GET', '/api/telephone', headers=proprio)[0], 200)
        self.assertFalse(self.call('GET', '/api/me', headers=tiers)[1].get('telephone'))
        self.assertTrue(self.call('GET', '/api/me', headers=proprio)[1].get('telephone'))
        code, page, h = self.call('GET', '/telephone', headers=proprio, raw=True)
        self.assertEqual(code, 200)
        self.assertIn('Espace privé', page.decode('utf-8'))
        self.assertIn("frame-ancestors 'none'", h.get('Content-Security-Policy', ''))

    def test_module_desactive_404(self):
        with patch.object(server, 'TEL', None):
            self.assertEqual(self.call('GET', '/api/telephone')[0], 404)
            self.assertEqual(self.call('POST', '/api/telephone/evenements', ev())[0], 404)
            self.assertEqual(self.call('GET', '/telephone')[0], 404)
            self.assertFalse(self.call('GET', '/api/me')[1].get('telephone'))

    def test_reponse_assistee_http(self):
        self.tel.generateur = lambda m, c, i: "Bon réveillon !\nÀ demain soir\nBises"
        self.assertEqual(self.call('POST', '/api/telephone/consentement', {'appareil': APP, 'partage': True, 'appels': False, 'lieux': False, 'pause': False, 'reponse': True, 'retention_jours': 7})[0], 200)
        r = self.call('POST', '/api/telephone/reponse', {'appareil': APP, 'message': 'Tu viens ce soir ?', 'canal': 'whatsapp', 'intention': 'nouvel an'})
        self.assertEqual(r[0], 200)
        self.assertEqual(r[1]['brouillons'], ['Bon réveillon !', 'À demain soir', 'Bises'])
        self.assertTrue(self.call('GET', '/api/telephone')[1]['appareils'][0]['reponse'])
        agent = {'X-MC-Token': 'fixture-token', 'X-Gona': '1', 'Content-Type': 'application/json'}
        self.assertEqual(self.call('POST', '/api/telephone/reponse', {'appareil': APP, 'message': 'x', 'canal': 'sms'}, headers=agent)[0], 403)
        self.assertIn(self.call('POST', '/api/telephone/reponse', {'appareil': APP, 'message': 'x', 'canal': 'sms'}, headers={})[0], (400, 401))   # marqueur anti-CSRF exigé avant tout

    def test_notification_http(self):
        # Consentement notification distinct : refusé sans lui, accepté avec, coupé par la purge.
        base = {'appareil': APP, 'partage': True, 'appels': False, 'lieux': False, 'pause': False, 'retention_jours': 7}
        evn = ev(source='notification', resume='RDV dentiste demain', cle='9' * 24)
        self.assertEqual(self.call('POST', '/api/telephone/consentement', base)[0], 200)
        self.assertEqual(self.call('POST', '/api/telephone/evenements', evn)[0], 403)
        self.assertEqual(self.call('POST', '/api/telephone/consentement', dict(base, notification=True))[0], 200)
        self.assertTrue(self.call('GET', '/api/telephone')[1]['appareils'][0]['notification'])
        self.assertEqual(self.call('POST', '/api/telephone/evenements', evn)[0], 200)
        self.assertTrue(self.call('POST', '/api/telephone/evenements', evn)[1]['doublon'])
        self.assertEqual(self.call('GET', '/api/telephone')[1]['propositions'][0]['source'], 'notification')
        self.assertEqual(self.call('POST', '/api/telephone/purge', {})[0], 200)
        self.assertFalse(self.call('GET', '/api/telephone')[1]['appareils'][0]['notification'])

    def test_parcours_http_complet(self):
        # 1. le téléphone déclare ses consentements (sources distinctes)
        c = self.call('POST', '/api/telephone/consentement', {'appareil': APP, 'partage': True, 'appels': True, 'lieux': False, 'pause': False, 'retention_jours': 7})
        self.assertEqual(c[0], 200)
        # 2. événement refusé pour une source non consentie
        self.assertEqual(self.call('POST', '/api/telephone/evenements', ev(source='lieu', genre='lieu', zone='LAB3D', resume='Arrivée', quand='', cle='b' * 24))[0], 403)
        # 3. partage explicite -> proposition
        du = ev(quand='2026-01-05T10:30')
        e = self.call('POST', '/api/telephone/evenements', du)
        self.assertEqual(e[0], 200)
        pid = e[1]['id']
        # 4. doublon
        self.assertTrue(self.call('POST', '/api/telephone/evenements', du)[1]['doublon'])
        # 5. visible dans l'espace privé, sans rappel d'office
        etat = self.call('GET', '/api/telephone')[1]
        self.assertEqual(len(etat['propositions']), 1)
        self.assertEqual(etat['rappels'], [])
        # 6. décision : accepter
        self.assertEqual(self.call('POST', '/api/telephone/propositions', {'id': pid, 'action': 'accepter'})[0], 200)
        etat = self.call('GET', '/api/telephone')[1]
        self.assertEqual([r['resume'] for r in etat['rappels']], ['Rendez-vous dentiste'])
        rid = etat['rappels'][0]['id']
        # 7. le téléphone récupère ce qui est dû et l'affiche une fois
        n = self.call('GET', '/api/telephone/a-notifier?appareil=' + APP)[1]
        self.assertEqual([x['id'] for x in n['rappels']], [rid])
        self.assertEqual(self.call('POST', '/api/telephone/notifie', {'id': rid})[0], 200)
        self.assertEqual(self.call('GET', '/api/telephone/a-notifier?appareil=' + APP)[1]['rappels'], [])
        # 8. une requête sans marqueur X-Gona est refusée
        self.assertEqual(self.call('POST', '/api/telephone/evenements', ev(cle='c' * 24), headers={k: v for k, v in OWNER.items() if k != 'X-Gona'})[0], 400)
        # 9. purge totale depuis l'espace privé
        self.assertEqual(self.call('POST', '/api/telephone/purge', {})[0], 200)
        etat = self.call('GET', '/api/telephone')[1]
        self.assertEqual((etat['propositions'], etat['rappels']), ([], []))
        # 10. après révocation, l'appareil ne peut plus rien envoyer
        self.call('POST', '/api/telephone/consentement', {'appareil': APP, 'partage': True, 'appels': False, 'lieux': False, 'pause': False, 'retention_jours': 7}) if False else None
        self.assertEqual(self.call('POST', '/api/telephone/revoquer', {'appareil': APP})[0], 200)
        self.assertEqual(self.call('POST', '/api/telephone/evenements', ev(cle='d' * 24))[0], 403)


if __name__ == '__main__':
    unittest.main()
