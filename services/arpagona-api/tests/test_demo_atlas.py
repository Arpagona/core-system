"""Mode démo Laura sur Atlas : routes /api/demo/laura/*, cloisonnement, aucune fuite, aucun envoi.

Comptes synthétiques : alice est autorisée à la démo, bruno non.
"""
import json
import unittest
from pathlib import Path

import test_tasks as base
from arpagona_api.demo_laura import DemoLaura


class DemoAtlasTest(base.TasksTest):
    def setUp(self):
        super().setUp()
        self.app.demo = DemoLaura(Path(self.tmp.name) / "demo-laura.db")
        self.app.demo_logins = {"alice"}

    def call(self, c, method, path, body=None):
        status, raw, _ = c.call(method, path, body) if body is not None else c.call(method, path)
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw

    def test_me_annonce_le_bouton_au_seul_compte_autorise(self):
        self.assertTrue(self.call(self.client("alice"), "GET", "/api/me")[1].get("demo_laura"))
        self.assertNotIn("demo_laura", self.call(self.client("bruno"), "GET", "/api/me")[1])

    def test_compte_non_autorise_recoit_404_partout(self):
        c = self.client("bruno")
        for method, path in [("GET", "/api/demo/laura/etat"), ("GET", "/api/demo/laura/section/ventes"),
                             ("POST", "/api/demo/laura/entrer"), ("POST", "/api/demo/laura/chat"),
                             ("POST", "/api/demo/laura/quitter"), ("POST", "/api/demo/laura/brouillon")]:
            body = {} if method == "POST" else None
            self.assertEqual(self.call(c, method, path, body)[0], 404, path)
        self.assertFalse(DemoLaura(Path(self.tmp.name) / "demo-laura.db").etat()["actif"], "un 404 n'active rien")

    def test_non_connecte_recoit_401(self):
        from test_api import Client
        self.assertEqual(self.call(Client(self.port), "GET", "/api/demo/laura/etat")[0], 401)

    def test_demo_non_configuree_recoit_404_meme_pour_alice(self):
        self.app.demo = None
        self.assertEqual(self.call(self.client("alice"), "GET", "/api/demo/laura/etat")[0], 404)

    def test_section_refusee_tant_que_la_demo_est_inactive(self):
        c = self.client("alice")
        status, body = self.call(c, "GET", "/api/demo/laura/section/ventes")
        self.assertEqual((status, body["actif"]), (409, False))

    def test_aller_retour_et_purge(self):
        c = self.client("alice")
        status, etat = self.call(c, "POST", "/api/demo/laura/entrer", {})
        self.assertEqual((status, etat["actif"]), (200, True))
        status, ventes = self.call(c, "GET", "/api/demo/laura/section/ventes")
        self.assertEqual(status, 200)
        self.assertGreater(len(ventes["factures"]), 300)
        status, etat = self.call(c, "POST", "/api/demo/laura/quitter", {})
        self.assertEqual((status, etat["actif"]), (200, False))
        self.assertEqual(self.call(c, "GET", "/api/demo/laura/section/ventes")[0], 409)
        actions = [r["action"] for r in self.store.audit_rows(50)]
        self.assertIn("demo_laura_entree", actions)
        self.assertIn("demo_laura_sortie", actions)

    def test_la_bascule_ne_met_aucune_donnee_de_salon_dans_le_journal_reel(self):
        c = self.client("alice")
        self.call(c, "POST", "/api/demo/laura/entrer", {})
        self.call(c, "POST", "/api/demo/laura/chat", {"text": "CA du mois ?"})
        self.call(c, "POST", "/api/demo/laura/quitter", {})
        journal = json.dumps([dict(r) for r in self.store.audit_rows(100)], default=str)
        for marqueur in ("Écrin", "DEMO-", "Godet", "Keune"):
            self.assertNotIn(marqueur, journal)

    def test_chat_demo_repond_sans_toucher_au_fil_reel(self):
        c = self.client("alice")
        self.call(c, "POST", "/api/demo/laura/entrer", {})
        before = self.store.conversation_for(self.uid("alice"))
        status, rep = self.call(c, "POST", "/api/demo/laura/chat", {"text": "Quelles anomalies sur le relevé ?"})
        self.assertEqual(status, 200)
        self.assertEqual(rep["intention"], "rapprochement")
        self.assertIn("[DEMO]", rep["texte"])
        self.assertEqual(self.store.conversation_for(self.uid("alice"))["id"], before["id"])
        self.assertEqual(self.call(c, "POST", "/api/demo/laura/chat", {"text": ""})[0], 400)
        self.assertEqual(self.call(c, "POST", "/api/demo/laura/chat", {"text": "x" * 2001})[0], 400)

    def test_marqueur_reel_absent_de_toutes_les_sections(self):
        """Un marqueur synthétique posé dans le compte réel n'apparaît dans aucune section de démo."""
        marqueur = "MARQUEUR-REEL-ALICE-7731"
        self.store.audit(self.uid("alice"), "note_reelle", marqueur)
        c = self.client("alice")
        self.call(c, "POST", "/api/demo/laura/entrer", {})
        for nom in ("entreprise", "ventes", "banque", "rapprochement", "fournisseurs", "stocks", "immobilisations",
                    "provisions", "brouillons", "relances", "agenda", "briefing", "journal", "exports"):
            status, body = self.call(c, "GET", f"/api/demo/laura/section/{nom}")
            self.assertEqual(status, 200, nom)
            self.assertNotIn(marqueur, json.dumps(body), nom)
        self.assertEqual(self.call(c, "GET", "/api/demo/laura/section/inconnue")[0], 404)

    def test_exception_et_brouillon_sont_des_simulations_idempotentes(self):
        c = self.client("alice")
        self.call(c, "POST", "/api/demo/laura/entrer", {})
        etat = {}
        for _ in range(2):
            self.assertEqual(self.call(c, "POST", "/api/demo/laura/exception", {"ref": "DEMO-X-1"})[0], 200)
            status, etat = self.call(c, "POST", "/api/demo/laura/brouillon", {"ref": "DEMO-B-1"})
            self.assertEqual(status, 200)
        self.assertEqual(etat["brouillons_approuves"], ["DEMO-B-1"])
        self.assertEqual(self.call(c, "POST", "/api/demo/laura/brouillon", {"ref": "REEL-1"})[0], 404)

    def test_les_comptes_voient_des_etats_de_demo_distincts_de_leurs_donnees(self):
        self.call(self.client("alice"), "POST", "/api/demo/laura/entrer", {})
        self.assertEqual(self.call(self.client("bruno"), "GET", "/api/me")[0], 200)
        self.assertEqual(self.call(self.client("bruno"), "GET", "/api/demo/laura/etat")[0], 404)

    def test_aucun_envoi_possible_depuis_la_demo(self):
        from arpagona_api import demo_laura
        source = Path(demo_laura.__file__).read_text(encoding="utf-8")
        for interdit in ("import mailer", "smtplib", "urllib.request", "requests", "socket"):
            self.assertNotIn(interdit, source)


if __name__ == "__main__":
    unittest.main()
