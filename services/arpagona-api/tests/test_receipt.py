"""Reçu de fin de mission : contenu, états, approbations, masquage des secrets, isolation."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_beta import BetaTest as _Beta  # noqa: E402
BetaTest = _Beta
from arpagona_api.receipt import public_links, scrub, tool_name  # noqa: E402


class ReceiptTest(BetaTest):
    """Réutilise le banc du palier beta (faux moteur, vrai serveur HTTP, vraie base temporaire)."""

    def receipt_of(self, client, mission_id):
        status, body, _ = client.call("GET", f"/api/missions/receipt?id={mission_id}")
        return status, json.loads(body)

    def mission(self, text="prépare la relance Dupont", tools=(), state=None):
        """Mission réelle : POST /api/chat contre le faux moteur ; renvoie l'identifiant de mission."""
        self.engine.tools = list(tools)
        self.engine.next_status = state
        before = {m["id"] for m in json.loads(self.alice.call("GET", "/api/missions")[1])["missions"]}
        self.assertEqual(self.alice.call("POST", "/api/chat", {"text": text})[0], 200)
        new = [m for m in json.loads(self.alice.call("GET", "/api/missions")[1])["missions"] if m["id"] not in before]
        self.assertEqual(len(new), 1)
        return new[0]["id"], None

    def test_recu_mission_reussie(self):
        mid, _ = self.mission(tools=["search_web", "read_file", "search_web"])
        status, body = self.receipt_of(self.alice, mid)
        self.assertEqual(status, 200)
        r = body["receipt"]
        self.assertEqual(r["statut"], "terminee")
        self.assertEqual(r["demande"], "prépare la relance Dupont")
        self.assertAlmostEqual(r["cout_usd"], 0.0025)
        self.assertEqual(r["outils"], [{"nom": "search_web", "appels": 2}, {"nom": "read_file", "appels": 1}])
        self.assertEqual(r["approbations"], {"demandees": 0, "accordees": 0, "refusees": 0, "en_attente": 0})
        self.assertEqual(r["reste"], [])
        self.assertIn("search_web ×2", r["texte"])
        self.assertIn("0.0025 $", r["texte"])

    def test_recu_mission_echouee(self):
        mid, _ = self.mission("tâche qui échoue", tools=["read_file"], state="failed")
        status, body = self.receipt_of(self.alice, mid)
        self.assertEqual(status, 200)
        self.assertEqual(body["receipt"]["statut"], "echouee")
        self.assertIn("échouée", body["receipt"]["texte"])
        self.assertTrue(any("échouée" in item for item in body["receipt"]["reste"]))

    def test_recu_mission_interrompue(self):
        mid = self.store.start_mission(self.alice_user["id"], 1, "run_arret", "mission longue")
        self.store.finish_mission(mid, "arretee", "", 0.0003, "demande")
        self.store.record_mission_tool(self.alice_user["id"], mid, "search_web")
        status, body = self.receipt_of(self.alice, mid)
        self.assertEqual(status, 200)
        r = body["receipt"]
        self.assertEqual(r["statut"], "arretee")
        self.assertEqual(r["statut_libelle"], "interrompue")
        self.assertTrue(any("interrompue" in item for item in r["reste"]))

    def test_pas_de_recu_pour_simple_reponse(self):
        mid, _ = self.mission("bonjour")  # aucun outil, aucun brouillon, aucun lien
        status, body = self.receipt_of(self.alice, mid)
        self.assertEqual((status, body["receipt"]), (200, None))
        data = json.loads(self.alice.call("GET", "/api/conversation")[1])
        self.assertIsNone([m for m in data["messages"] if m["role"] == "assistant"][-1]["receipt"])

    def test_cout_visible_membre(self):
        mid = self.store.start_mission(self.bruno_user["id"], 1, "run_membre", "mission membre")
        self.store.finish_mission(mid, "terminee", "ok", 0.004, None)
        self.store.record_mission_tool(self.bruno_user["id"], mid, "read_file")
        status, body = self.receipt_of(self.bruno, mid)
        self.assertEqual(status, 200)
        self.assertAlmostEqual(body["receipt"]["cout_usd"], 0.004)

    def test_recu_mission_en_cours_refuse(self):
        mid = self.store.start_mission(self.alice_user["id"], 1, "run_vivant", "toujours en cours")
        status, _ = self.receipt_of(self.alice, mid)
        self.assertEqual(status, 409)

    def test_recu_approbation_refusee_et_en_attente(self):
        mid = self.store.start_mission(self.alice_user["id"], 1, "run_appr", "relance Dupont")
        refused = self.draft("Premier brouillon")
        waiting = self.draft("Second brouillon")
        self.assertEqual(self.alice.call("POST", "/api/drafts/decide",
                                         {"id": refused["id"], "approve": False, "empreinte": refused["empreinte"]})[0], 200)
        self.store.finish_mission(mid, "terminee", "Brouillons prêts", 0.01, None)
        # brouillons créés pendant la mission : on cale l'horodatage de la mission autour d'eux
        self.store._db.execute("UPDATE missions SET created_at = created_at - 60, ended_at = ended_at + 60 WHERE id = ?", (mid,))
        status, body = self.receipt_of(self.alice, mid)
        self.assertEqual(status, 200)
        r = body["receipt"]
        self.assertEqual(r["approbations"], {"demandees": 2, "accordees": 0, "refusees": 1, "en_attente": 1})
        decisions = {d["id"]: d["decision"] for d in r["livrables"]["brouillons"]}
        self.assertEqual(decisions[refused["id"]], "refusée")
        self.assertEqual(decisions[waiting["id"]], "en attente")
        self.assertTrue(any("décision" in item for item in r["reste"]))
        self.assertIn("1 refusée(s)", r["texte"])

    def test_recu_sans_fuite_de_secret(self):
        secret_request = ("lis /home/thibaud/.hermes/profiles/gpt5/.env avec Bearer abcdef1234567890XYZ "
                          "token: ghp_ABCDEFGHIJKLMNOP1234 et /opt/arpagona/secret/cle.pem")
        result = ("Fait. Voir https://exemple.invalid/doc?token=SECRET123#frag et "
                  "https://exemple.invalid/a/b. Clé sk-live-ABCDEFGH12345678 dans /root/.ssh/id_ed25519")
        mid = self.store.start_mission(self.alice_user["id"], 1, "run_secret", secret_request)
        self.store.finish_mission(mid, "terminee", result, 0.002, None)
        for name in ("lecture /etc/passwd", "outil;rm -rf", "x" * 200):
            self.store.record_mission_tool(self.alice_user["id"], mid, tool_name(name))
        status, body = self.receipt_of(self.alice, mid)
        text = json.dumps(body, ensure_ascii=False)
        for forbidden in ("/home/thibaud", ".hermes", "/opt/arpagona", "/root", "abcdef1234567890XYZ",
                          "ghp_ABCDEFGH", "SECRET123", "sk-live", "frag", "id_ed25519", "cle.pem"):
            self.assertNotIn(forbidden, text, forbidden)
        self.assertEqual(body["receipt"]["livrables"]["liens"],
                         ["https://exemple.invalid/doc", "https://exemple.invalid/a/b"])
        for tool in body["receipt"]["outils"]:
            self.assertLessEqual(len(tool["nom"]), 60)
            self.assertRegex(tool["nom"], r"^[A-Za-z0-9_.:-]+$")
        # le texte du résultat n'est jamais recopié
        self.assertNotIn("Fait.", text)

    def test_recu_isole_entre_comptes(self):
        mid = self.store.start_mission(self.alice_user["id"], 1, "run_priv", "mission d'Alice")
        self.store.finish_mission(mid, "terminee", "ok", 0.001, None)
        self.assertEqual(self.receipt_of(self.bruno, mid)[0], 404)
        self.assertEqual(self.receipt_of(self.alice, mid)[0], 200)
        anonymous = type(self.alice)(self.port)
        self.assertEqual(anonymous.call("GET", f"/api/missions/receipt?id={mid}")[0], 401)

    def test_recu_identifiant_invalide(self):
        self.assertEqual(self.alice.call("GET", "/api/missions/receipt?id=abc")[0], 400)
        self.assertEqual(self.alice.call("GET", "/api/missions/receipt?id=99999")[0], 404)

    def test_recu_expose_dans_la_conversation(self):
        mid, _ = self.mission(tools=["search_web"])
        data = json.loads(self.alice.call("GET", "/api/conversation")[1])
        answers = [m for m in data["messages"] if m["role"] == "assistant"]
        self.assertEqual(answers[-1]["receipt"]["mission"], mid)
        self.assertEqual(answers[-1]["receipt"]["outils"], [{"nom": "search_web", "appels": 1}])
        self.assertIsNone(next(m for m in data["messages"] if m["role"] == "user").get("receipt"))

    def test_masquage_unitaire(self):
        self.assertNotIn("/home", scrub("voir /home/x/y et ~/secret"))
        self.assertNotIn("0123456789abcdef0123456789abcdef", scrub("hash 0123456789abcdef0123456789abcdef"))
        self.assertEqual(public_links("a https://h.invalid/p?k=v b"), ["https://h.invalid/p"])
        self.assertEqual(tool_name("a b/c;d"), "abcd")


# Ne rejouer que les tests du reçu, pas ceux du palier beta dont on réutilise le banc.
for _name in dir(BetaTest):
    if _name.startswith("test_") and _name not in ReceiptTest.__dict__:
        setattr(ReceiptTest, _name, None)
del BetaTest, _Beta  # sinon le chargeur rejouerait aussi la classe importée


if __name__ == "__main__":
    unittest.main()
