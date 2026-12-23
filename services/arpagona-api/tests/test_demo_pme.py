"""PME industrielle fictive (instance Atlas dédiée) : cohérence, quotidien idempotent,
rejeu isolé, validation simulée, agent réel (faux moteur en test), refus croisés."""
import json
import math
import re
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

from arpagona_api import demo_pme as module_pme
from arpagona_api.demo_pme import DemoPme, DemoPmeErreur, generer_jour
from arpagona_api.hermes import HermesClient
from arpagona_api.server import App, make_handler
from arpagona_api.store import Store
from test_api import Client, FakeEngine

TZ = ZoneInfo("Europe/Paris")
LUNDI = date(2026, 12, 14)


def maintenant(d: date, h: int, m: int = 0) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, tzinfo=TZ)


class DemoPmeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "demo-pme.db"
        self.pme = DemoPme(self.db, date_debut=LUNDI, maintenant=maintenant(LUNDI, 9))

    def tearDown(self):
        self.tmp.cleanup()

    def _section(self, pme, nom):
        return pme.section(nom)

    def test_jour_un_et_arc_coherent(self):
        etat = self.pme.etat()
        self.assertEqual(etat["jour"]["numero"], 1)
        self.assertEqual(etat["jour"]["date"], "2026-12-14")
        self.assertIn("[DÉMO]", etat["entreprise"]["marque_demo"])
        devis = self.pme.section("devis")
        refs = {d["ref"]: d for d in devis["documents"]}
        self.assertEqual(refs["DEVIS-2026-041"]["statut"], "A_CHIFFRER")
        prod = {d["ref"]: d for d in self.pme.section("production")["documents"]}
        self.assertEqual(prod["OF-2026-207"]["statut"], "EN_COURS")
        self.assertEqual(etat["kpis"]["devis_a_traiter"], 1)

        self.pme.avancer(1, maintenant=maintenant(LUNDI + timedelta(days=1), 9))
        events = self.pme.section("journal")["evenements"]
        ext = [e for e in events if e["effet_externe"]]
        self.assertEqual(len(ext), 1)
        self.assertEqual(ext[0]["statut"], "a_valider")
        self.assertEqual(ext[0]["type"], "devis_etabli")
        docs = {d["ref"]: d for d in self.pme.section("devis")["documents"]}
        self.assertEqual(docs["DEVIS-2026-041"]["statut"], "A_VALIDER")
        self.assertEqual(docs["DEVIS-2026-041"]["doc_action"], ext[0]["id"])

        self.pme.avancer(1, maintenant=maintenant(LUNDI + timedelta(days=2), 9))
        commandes = {d["ref"]: d for d in self.pme.section("commandes")["documents"]}
        self.assertEqual(commandes["CMD-2026-118"]["statut"], "CONFIRMEE")
        prod = {d["ref"]: d for d in self.pme.section("production")["documents"]}
        self.assertEqual(prod["PANNE-2026-014"]["statut"], "OUVERTE")
        self.assertEqual(prod["OF-2026-207"]["statut"], "ARRETE_PANNE")
        self.assertIn("OF-2026-208", prod)

        self.pme.avancer(3, maintenant=maintenant(LUNDI + timedelta(days=5), 9))
        fourn = {d["ref"]: d for d in self.pme.section("fournisseurs")["documents"]}
        self.assertIn("ALERTE-2026-021", fourn)
        self.assertEqual(fourn["ALERTE-2026-021"]["retard_jours"], 5)
        anomalies = {d["ref"]: d for d in self.pme.section("anomalies")["documents"]}
        self.assertEqual(anomalies["ANO-2026-009"]["ecart_pieces"], 6)
        factures = {d["ref"]: d for d in self.pme.section("factures")["documents"]}
        self.assertEqual(factures["FAC-2026-093"]["statut"], "A_VALIDER")
        self.assertEqual(factures["FAC-2026-093"]["montant_ht_cents"], 864000)
        self.assertEqual(self.pme.etat()["jour"]["numero"], 6)

    def test_premier_jour_par_defaut_est_la_veille(self):
        autre = DemoPme(Path(self.tmp.name) / "c.db", maintenant=maintenant(LUNDI, 9))
        self.assertEqual(autre.etat()["jour"]["date"], (LUNDI - timedelta(days=1)).isoformat())
        # le premier déclencheur réel du jour ajoute bien la journée datée d'aujourd'hui
        r = autre.cycle_quotidien(maintenant=maintenant(LUNDI, 9, 30))
        self.assertTrue(r["declenche"])
        self.assertEqual(r["jour_simule"], LUNDI.isoformat())

    def test_determinisme_meme_graine_meme_jour(self):
        self.assertEqual(generer_jour(9, "2026-12-22"), generer_jour(9, "2026-12-22"))
        autre = DemoPme(Path(self.tmp.name) / "b.db", date_debut=LUNDI, maintenant=maintenant(LUNDI, 9))
        self.pme.avancer(8, maintenant=maintenant(LUNDI, 10))
        autre.avancer(8, maintenant=maintenant(LUNDI, 10))
        for nom in ("devis", "commandes", "production", "fournisseurs", "factures", "anomalies"):
            self.assertEqual([d["ref"] for d in self.pme.section(nom)["documents"]],
                             [d["ref"] for d in autre.section(nom)["documents"]], nom)
        self.assertEqual(self.pme.etat()["jour"]["date"], autre.etat()["jour"]["date"])

    def test_cycle_quotidien_idempotent_et_distinct_de_l_accelere(self):
        self.pme.avancer(4, maintenant=maintenant(LUNDI, 9))
        self.assertEqual(self.pme.etat()["jour"]["numero"], 5)
        self.assertIsNone(self.pme.etat()["derniere_quotidienne_reelle"])
        jours = self.pme.section("journal")["jours"]
        self.assertEqual(jours[0]["mode"], "initial")
        self.assertTrue(all(j["mode"] == "accelere" for j in jours[1:]))

        # avant l'heure : rien
        r = self.pme.cycle_quotidien(maintenant=maintenant(date(2026, 12, 21), 6, 10))
        self.assertFalse(r["declenche"])
        # à l'heure : un seul nouveau jour, mode quotidien_reel
        r = self.pme.cycle_quotidien(maintenant=maintenant(date(2026, 12, 21), 6, 31))
        self.assertTrue(r["declenche"])
        self.assertEqual(r["numero"], 6)
        # deuxième appel le même jour réel : rien
        r2 = self.pme.cycle_quotidien(maintenant=maintenant(date(2026, 12, 21), 7, 0))
        self.assertFalse(r2["declenche"])
        etat = self.pme.etat()
        self.assertEqual(etat["jour"]["numero"], 6)
        self.assertEqual(etat["jour"]["mode_dernier"], "quotidien_reel")
        self.assertEqual(etat["derniere_quotidienne_reelle"], "2026-12-21")
        self.assertTrue(etat["premier_declenchement_reel"].startswith("2026-12-21T06:31"))
        modes = [j["mode"] for j in self.pme.section("journal")["jours"]]
        self.assertEqual(modes.count("quotidien_reel"), 1)
        self.assertEqual(modes.count("accelere"), 4)
        journal = self.pme.section("journal")["journal"]
        self.assertEqual(sum(1 for x in journal if x["kind"] == "declencheur_reel"), 1)

    def test_reprise_sans_doublon(self):
        self.pme.avancer(2, maintenant=maintenant(LUNDI, 9))
        avant = self.pme.etat()["jour"]
        db = self.pme._db()
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                refait = self.pme._appliquer_jour(db, avant["numero"], date.fromisoformat(avant["date"]),
                                                  "accelere", maintenant(LUNDI, 9))
        finally:
            db.close()
        self.assertFalse(refait, "une journée déjà écrite n'est jamais réécrite")
        reprise = DemoPme(self.db)   # rechargement sur le même fichier
        self.assertEqual(reprise.etat()["jour"]["numero"], avant["numero"])
        self.assertEqual(len(reprise.section("journal")["jours"]), 3)

    def test_validation_humaine_simulee_sans_envoi(self):
        self.pme.avancer(1, maintenant=maintenant(LUNDI, 9))
        ev = [e for e in self.pme.section("journal")["evenements"] if e["effet_externe"] == 1][0]
        r = self.pme.valider(ev["id"], "valide", par="thibaud", maintenant=maintenant(LUNDI, 10))
        self.assertTrue(r["ok"])
        self.assertEqual(r["effet"], "aucun envoi réel (simulation)")
        doc = {d["ref"]: d for d in self.pme.section("devis")["documents"]}["DEVIS-2026-041"]
        self.assertEqual(doc["statut"], "ENVOYE_SIMULE")
        self.assertIn("EFFET SIMULÉ", doc["mention"])
        self.assertNotIn("doc_action", doc)
        # deuxième décision : refusée par idempotence
        r2 = self.pme.valider(ev["id"], "refuse")
        self.assertFalse(r2["ok"])
        self.assertEqual(self.pme.section("journal")["validations"][0]["decision"], "valide")
        # un événement sans effet externe ne se valide pas
        autre = [e for e in self.pme.section("journal")["evenements"] if e["effet_externe"] == 0][0]
        with self.assertRaises(DemoPmeErreur):
            self.pme.valider(autre["id"], "valide")

    def test_evenement_a_la_demande(self):
        avant = self.pme.section("scenes")["scenes"]
        r = self.pme.evenement("retard_fournisseur", maintenant=maintenant(LUNDI, 11))
        self.assertTrue(r["ok"])
        self.assertEqual(r["evenement"]["type"], "retard_fournisseur")
        apres = self.pme.section("scenes")["scenes"]
        self.assertEqual(len(apres), len(avant) + 1)
        self.assertTrue(any("à la demande" in d["libelle"] or "Retard" in d["libelle"]
                            for d in self.pme.section("fournisseurs")["documents"]))
        with self.assertRaises(DemoPmeErreur):
            self.pme.evenement("inconnu")

    def test_instantane_et_rejeu_isole_sans_alterer_la_chronologie(self):
        self.pme.avancer(3, maintenant=maintenant(LUNDI, 9))
        self.assertTrue(self.pme.instantane("rdv-test", maintenant=maintenant(LUNDI, 9, 30))["ok"])
        avant = self.pme.etat()
        avant_jours = self.pme.section("journal")["jours"]
        r = self.pme.rejouer("rdv-test", 3, maintenant=maintenant(LUNDI, 10))
        self.assertTrue(r["ok"])
        self.assertTrue(r["chronologie_inchangee"], "l'empreinte de la chronologie réelle ne bouge pas")
        self.assertEqual(len(r["jours"]), 3)
        self.assertTrue(all(j["mode"] == "rejeu_isole" for j in r["jours"]))
        self.assertTrue(all(j["date"] > avant["jour"]["date"] for j in r["jours"]))
        apres = self.pme.etat()
        self.assertEqual(apres["jour"]["numero"], avant["jour"]["numero"])
        self.assertEqual(apres["jour"]["date"], avant["jour"]["date"])
        self.assertEqual(len(self.pme.section("journal")["jours"]), len(avant_jours))
        with self.assertRaises(DemoPmeErreur):
            self.pme.rejouer("absent", 2)
        with self.assertRaises(DemoPmeErreur):
            self.pme.instantane("../evasion")

    def test_agent_reel_avec_faux_moteur(self):
        engine = FakeEngine()
        try:
            client = HermesClient(engine.url, "cle-de-test")
            r = self.pme.agent_executer(client, timeout_s=10)
            self.assertTrue(r["fait"])
            self.assertEqual(r["statut"], "termine")
            self.assertTrue(r["reponse"].startswith("écho :"))
            self.assertTrue(r["run_id"])
            self.assertEqual(engine.sessions, ["demo-pme-2026-12-14"])
            self.assertEqual(self.pme.etat()["kpis"]["agents_en_attente"], 0)
            self.assertEqual(self.pme.section("journal")["agents"][0]["statut"], "termine")
            self.assertFalse(self.pme.agent_executer(client)["fait"])
        finally:
            engine.server.shutdown()
            engine.server.server_close()

    def test_module_sans_reseau(self):
        source = Path(module_pme.__file__).read_text(encoding="utf-8")
        for interdit in ("urllib", "http.client", "smtplib", "socket", "requests", "subprocess"):
            self.assertNotIn(interdit, source, interdit)


class DemoPmeRoutesTest(unittest.TestCase):
    """Routes /api/demo/pme/* : absentes sur une instance sans PME, 401 sans session."""

    PASSWORD = "mot-de-passe-fictif-pme"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "web").mkdir()
        (root / "web" / "index.html").write_text("<title>x</title>", encoding="utf-8")
        self.engine = FakeEngine()
        self.store = Store(str(root / "api.db"))
        self.store.add_user("alice", "Alice Fictive", self.PASSWORD)
        self.app = App(self.store, HermesClient(self.engine.url, "cle-de-test"), root / "web", False)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.engine.server.shutdown()
        self.engine.server.server_close()
        self.store.close()
        self.tmp.cleanup()

    def _client(self):
        c = Client(self.port)
        self.assertEqual(c.login("alice", self.PASSWORD), 200)
        return c

    def _call(self, c, method, path, body=None):
        status, raw, _ = c.call(method, path, body) if body is not None else c.call(method, path)
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw

    def test_sans_pme_configuree_tout_repond_404(self):
        c = self._client()
        self.assertNotIn("demo_pme", self._call(c, "GET", "/api/me")[1])
        for method, path in [("GET", "/api/demo/pme/etat"), ("GET", "/api/demo/pme/section/devis"),
                             ("POST", "/api/demo/pme/avancer")]:
            self.assertEqual(self._call(c, method, path, {} if method == "POST" else None)[0], 404, path)

    def test_pme_active_garde_la_session_et_expose_les_routes(self):
        self.app.demo_pme = DemoPme(Path(self.tmp.name) / "demo-pme.db", date_debut=LUNDI,
                                    maintenant=maintenant(LUNDI, 9))
        self.assertTrue(self._call(self._client(), "GET", "/api/me")[1].get("demo_pme"))
        anon = Client(self.port)
        self.assertEqual(self._call(anon, "GET", "/api/demo/pme/etat")[0], 401)
        c = self._client()
        status, etat = self._call(c, "GET", "/api/demo/pme/etat")
        self.assertEqual(status, 200)
        self.assertEqual(etat["jour"]["numero"], 1)
        status, r = self._call(c, "POST", "/api/demo/pme/avancer", {"jours": 1})
        self.assertEqual((status, r["jour"]["numero"]), (200, 2))
        status, r = self._call(c, "POST", "/api/demo/pme/evenement", {"type": "panne_machine"})
        self.assertEqual(status, 200)
        status, r = self._call(c, "POST", "/api/demo/pme/instantane", {"nom": "rdv"})
        self.assertEqual(status, 200)
        status, r = self._call(c, "POST", "/api/demo/pme/rejouer", {"nom": "rdv", "jours": 2})
        self.assertEqual((status, r["chronologie_inchangee"]), (200, True))
        status, r = self._call(c, "POST", "/api/demo/pme/agent/executer", {})
        self.assertEqual((status, r["statut"]), (200, "termine"))
        # le journal réel de l'instance ne contient aucune donnée métier de la PME
        audit = json.dumps([dict(x) for x in self.store.audit_rows(200)], default=str)
        self.assertNotIn("Devis Aéroval", audit)
        self.assertNotIn("flasques", audit)


if __name__ == "__main__":
    unittest.main()
