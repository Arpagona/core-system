import unittest
import atoi


class Titres(unittest.TestCase):
    def test_resultat_sans_requalifier_une_decision(self):
        self.assertEqual(atoi._titre_resultat('Peux-tu faire le geste du coffre (Coffre et mots de passe) ?', 'Sauvegarde'),
                         'Mettre tes mots de passe à l’abri')
        self.assertEqual(atoi._titre_resultat('Refuser la connexion GitHub ?', 'Sécurité'), 'Sécurité')
