"""Compta rangée sous Modules : VIDE pour chaque compte, cloisonnée, jamais alimentée depuis une autre installation.

Négatifs : aucun émetteur par défaut, aucune route d'un émetteur LAB3D/ARPAGONA (humain ET agent), compte sans accord = 404,
dossiers de données distincts par compte, aucun fichier créé tant que personne ne configure d'entreprise.
"""
import tempfile
import unittest
from pathlib import Path

from arpagona_api import compta
from arpagona_api.perso import Perso, parse_grants
from entites_test import installer


class ComptaModuleVideTests(unittest.TestCase):
    def setUp(self):
        compta.configure_entites({})
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "perso"
        self.p = Perso(self.root, parse_grants("thibaud=compta;stephane=compta"))

    def tearDown(self):
        installer()
        self.tmp.cleanup()

    def test_compta_vide_pour_chaque_compte_accorde(self):
        for login in ("thibaud", "stephane"):
            r = self.p.handle(login, "compta", "GET", [], {}, None)
            self.assertEqual(r.status, 200)
            self.assertEqual(r.payload["entites"], [])
            self.assertEqual(r.payload["logos"], [])

    def test_aucune_route_d_emetteur_prive_humain_ni_agent(self):
        for ent in ("lab3d", "arpagona"):
            for login in ("thibaud", "stephane"):
                self.assertEqual(self.p.handle(login, "compta", "GET", [ent], {}, None).status, 404)
                self.assertEqual(self.p.handle(login, "compta", "GET", [ent, "doc", "1"], {}, None).status, 404)
                self.assertEqual(self.p.handle(login, "compta", "POST", [ent, "client"], {}, {"name": "x"}).status, 404)
                self.assertEqual(self.p.handle_agent(login, "POST", [ent, "client_chercher"], {"q": "a"}).status, 404)
                self.assertEqual(self.p.handle_agent(login, "POST", [ent, "devis_vocal"], {"client": "a"}).status, 404)
                self.assertEqual(self.p.handle_agent(login, "GET", [ent, "doc", "1"], None).status, 404)

    def test_compte_sans_accord_404_partout(self):
        for parts in ([], ["lab3d"], ["lab3d", "doc", "1"]):
            self.assertEqual(self.p.handle("mael", "compta", "GET", parts, {}, None).status, 404)
        self.assertEqual(self.p.handle_agent("mael", "POST", ["lab3d", "client_chercher"], {"q": "a"}).status, 404)
        self.assertEqual(self.p.modules("mael"), [])

    def test_aucun_fichier_cree_sans_configuration_explicite(self):
        for login in ("thibaud", "stephane"):
            self.p.handle(login, "compta", "GET", [], {}, None)
            self.p.handle("thibaud", "compta", "GET", ["lab3d"], {}, None)
        self.assertFalse(any(self.root.rglob("compta.db")))

    def test_donnees_separees_par_compte_quand_une_entreprise_est_configuree(self):
        compta.configure_entites({"atelier": {"nom": "Atelier Fictif", "code": "atl"}})
        self.p.handle("thibaud", "compta", "POST", ["atelier", "client"], {}, {"name": "Client de Thibaud", "kind": "pro"})
        t = self.p.handle("thibaud", "compta", "GET", ["atelier"], {}, None).payload
        s = self.p.handle("stephane", "compta", "GET", ["atelier"], {}, None).payload
        self.assertEqual(len(t["clients"]), 1)
        self.assertEqual(s["clients"], [])
        dbs = sorted(str(x.relative_to(self.root)) for x in self.root.rglob("compta.db"))
        self.assertEqual(len(dbs), 2)
        self.assertTrue(dbs[0].startswith("stephane/") and dbs[1].startswith("thibaud/"))
        self.assertEqual(self.p.handle("mael", "compta", "GET", ["atelier"], {}, None).status, 404)


if __name__ == "__main__":
    unittest.main()
