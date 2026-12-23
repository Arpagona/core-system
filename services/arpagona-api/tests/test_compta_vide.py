"""Compta VIDE par défaut : aucun émetteur, aucune donnée, aucune route d'un émetteur d'une autre installation.

Cause racine corrigée : les émetteurs LAB3D/ARPAGONA de GONA étaient écrits dans le code commun, donc créés (vides, avec leurs
noms) sur toute installation qui recevait le code. Désormais les émetteurs sont une configuration propre à l'installation.
"""
import json
import tempfile
import unittest
from pathlib import Path

from arpagona_api import compta
from arpagona_api.compta import Compta, ComptaError
from entites_test import installer


class ComptaVideTests(unittest.TestCase):
    def setUp(self):
        compta.configure_entites({})
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "compta"

    def tearDown(self):
        installer()          # restaure les émetteurs fictifs des autres bancs
        self.tmp.cleanup()

    def test_defaut_aucun_emetteur(self):
        c = Compta(self.root, git=False)
        self.assertEqual(c.resume(), [])
        self.assertEqual(compta.ENTITES, {})

    def test_aucune_base_creee_sans_emetteur(self):
        c = Compta(self.root, git=False)
        c.resume()
        self.assertFalse(self.root.exists() and any(self.root.iterdir()))

    def test_entite_du_code_refusee(self):
        c = Compta(self.root, git=False)
        for e in ("lab3d", "arpagona"):
            with self.assertRaises(ComptaError) as cm:
                c.etat(e)
            self.assertEqual(cm.exception.status, 404)
        self.assertFalse(self.root.exists() and any(self.root.iterdir()))

    def test_fichier_absent_illisible_ou_vide_donne_compta_vide(self):
        for contenu in (None, "pas du json", "[]", "{}", '{"X": {"nom": "x"}}', '{"ok": {"nom": ""}}'):
            p = Path(self.tmp.name) / "e.json"
            if contenu is not None:
                p.write_text(contenu)
            self.assertEqual(compta.charger_entites(str(p) if contenu is not None else str(Path(self.tmp.name) / "absent.json")), {})
        self.assertEqual(compta.charger_entites(""), {})

    def test_emetteur_configure_par_installation(self):
        p = Path(self.tmp.name) / "e.json"
        p.write_text(json.dumps({"atelier": {"nom": "Atelier Fictif", "code": "atl"}}))
        self.assertEqual(compta.charger_entites(str(p)), {"atelier": "Atelier Fictif"})
        self.assertEqual(compta.CODES["atelier"], "ATL")
        c = Compta(self.root, git=False)
        self.assertEqual([e["id"] for e in c.resume()], ["atelier"])
        self.assertEqual(c.profil("atelier")["nom_commercial"], "Atelier Fictif")

    def test_aucun_nom_d_entreprise_dans_le_code_de_production(self):
        src = Path(compta.__file__).read_text()
        self.assertIn("ENTITES = {}", src)
        self.assertNotIn("'lab3d': 'LAB3D'", src)
        self.assertNotIn("'arpagona': 'ARPAGONA'", src)


if __name__ == "__main__":
    unittest.main()
