import json
import unittest
from unittest.mock import patch

if __package__:
    from . import test_atelier as banc
else:
    import test_atelier as banc
from atelier_sunset3d import demo


class Demo(unittest.TestCase):
    def test_contrat(self):
        d = demo()
        self.assertEqual(d, demo())
        self.assertIs(d['fictif'], True)
        self.assertIs(d['gona']['envoi'], False)
        texte = json.dumps(d, ensure_ascii=False)
        self.assertNotRegex(texte, r'(?i)/home|~|http|@|[<>]|[a-z]:\\\\')
        sans_refs = texte.replace('Hermès/Kanban', '').replace('démo/FICT-', '')
        self.assertNotIn('/', sans_refs)
        self.assertEqual([p['id'] for p in d['postes']],
                         ['reception', 'poste-1', 'poste-2', 'poste-3', 'poste-4', 'technique'])
        missions = [p['mission'] for p in d['postes']]
        for m in missions:
            self.assertEqual(set(m), set('ref titre responsable etat etat_code maj blocage echange resultat avancement'.split()))
        self.assertEqual(missions[1]['etat_code'], 'bloque')
        self.assertEqual(missions[1]['blocage'], {
            'categorie': 'technique', 'cause': 'Pièce jointe absente',
            'detail': "La preuve demandée n'est pas rattachée à la mission.",
            'action': 'Rattacher la pièce jointe au dossier, puis relancer la vérification.'
        })
        self.assertIsNone(missions[-1]['maj'])
        self.assertEqual(missions[-1]['echange'], [])
        codes = [m['etat_code'] for m in missions]
        self.assertEqual(d['compteurs'], dict(atoi=codes.count('a_toi'), blocages=codes.count('bloque'),
                                             resultats=codes.count('termine'), production=codes.count('en_cours')))
        self.assertEqual(d['compteurs'], dict(atoi=1, blocages=1, resultats=1, production=2))


class Routes(unittest.TestCase):
    harnais = banc.AtelierDansMissionControl
    setUpClass = classmethod(harnais.setUpClass.__func__)
    tearDownClass = classmethod(harnais.tearDownClass.__func__)
    setUp = harnais.setUp
    tearDown = harnais.tearDown
    requete = harnais.requete
    session = harnais.session

    def test_pages(self):
        for suffixe, texte in [('', b'banc de test V2'), ('?vue=sunset', b'sunset.js'),
                               ('?vue=sunset3d', b'sunset3d.js')]:
            code, headers, body = self.requete('/atelier' + suffixe)
            self.assertEqual(code, 200)
            self.assertIn(texte, body)
            self.assertIn("frame-ancestors 'self'", headers['Content-Security-Policy'])
        for chemin in ('/sunset3d.js', '/sunset3d.css', '/vendor/three.module.min.js'):
            self.assertEqual(self.requete(chemin)[0], 200)

    def test_session_sans_base(self):
        chemin = '/api/atelier/sunset3d/demo'
        with patch.object(banc.server, 'atelier_banc') as acces:
            self.assertEqual(self.requete(chemin)[0], 401)
            code, _, d = self.requete(chemin, entetes=self.session())
            self.assertEqual(code, 200)
            self.assertEqual(d, demo())
            acces.assert_not_called()
