"""Garde-fous de coût : seuil d'alerte par mission, plafond dur, plafond mensuel, estimation des tâches planifiées.

Moteur simulé : exécutions longues, compteurs de session qui montent, arrêt demandé par le serveur.
Le « modèle » du faux moteur ignore toute consigne : seule l'action du serveur peut tenir les limites.
La preuve sur le vrai moteur se fait sur le banc Atlas, pas ici.
"""
from __future__ import annotations

import json
import math
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_api import Client, PASSWORD_A, PASSWORD_B  # noqa: E402
from arpagona_api import costguard  # noqa: E402
from arpagona_api.hermes import HermesClient  # noqa: E402
from arpagona_api.server import App, make_handler, run_due_engagement  # noqa: E402
from arpagona_api.store import Store  # noqa: E402

SERVICE = "jeton-de-service-de-test"


class SlowEngine:
    """Moteur dont les exécutions durent jusqu'à `finish()` ou un arrêt. Compteurs de session pilotables."""

    def __init__(self, auto_complete: bool = False):
        self.runs: dict[str, dict] = {}
        self.sessions: dict[str, list[int]] = {}
        self.stopped: list[str] = []
        self.inputs: list[str] = []
        self.instructions: list = []
        self.stop_works = True
        self.auto_complete = auto_complete
        self.sessions_api = True
        engine = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def _send(self, status, payload):
                body = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                if self.headers.get("Authorization") != "Bearer cle-de-test":
                    return self._send(401, {})
                if self.path.endswith("/stop"):
                    run_id = self.path.split("/")[3]
                    if engine.stop_works and run_id in engine.runs:
                        engine.stopped.append(run_id)
                        if engine.runs[run_id]["status"] == "running":
                            engine.runs[run_id]["status"] = "cancelled"
                        return self._send(200, {"run_id": run_id, "status": "stopping"})
                    return self._send(500, {})
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                run_id = f"run_{len(engine.runs) + 1}"
                engine.inputs.append(data["input"])
                engine.instructions.append(data.get("instructions"))
                engine.runs[run_id] = {"status": "completed" if engine.auto_complete else "running",
                                       "session": data["session_id"], "output": "", "usage": {}}
                if engine.auto_complete:
                    engine.finish(run_id, "brouillon prêt", 10_000, 500)
                else:
                    engine.sessions.setdefault(data["session_id"], [0, 0])
                self._send(202, {"run_id": run_id, "status": "started"})

            def do_GET(self):
                if self.path == "/v1/health":
                    return self._send(200, {"status": "ok"})
                if self.path.startswith("/api/sessions/"):
                    sid = self.path.split("/")[3]
                    if not engine.sessions_api:
                        return self._send(404, {})
                    if sid not in engine.sessions:
                        return self._send(404, {})
                    tin, tout = engine.sessions[sid]
                    return self._send(200, {"session": {"id": sid, "input_tokens": tin, "output_tokens": tout}})
                run_id = self.path.split("/")[3]
                run = engine.runs.get(run_id)
                if run is None:
                    return self._send(404, {})
                if self.path.endswith("/events"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    try:
                        while engine.runs[run_id]["status"] == "running":
                            time.sleep(0.02)
                        if engine.runs[run_id]["output"]:
                            self.wfile.write(("data: " + json.dumps({"event": "message.delta",
                                                                     "delta": engine.runs[run_id]["output"]}) + "\n\n").encode())
                    except OSError:
                        pass
                    return
                self._send(200, {"run_id": run_id, "status": run["status"], "output": run["output"],
                                 "usage": run["usage"]})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def burn(self, session: str, tokens_in: int, tokens_out: int = 0) -> None:
        counters = self.sessions.setdefault(session, [0, 0])
        counters[0] += tokens_in
        counters[1] += tokens_out

    def finish(self, run_id: str, output: str, tokens_in: int, tokens_out: int) -> None:
        run = self.runs[run_id]
        run["output"] = output
        run["usage"] = {"input_tokens": tokens_in, "output_tokens": tokens_out,
                        "total_tokens": tokens_in + tokens_out}
        run["status"] = "completed"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def wait_for(predicate, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        value = predicate()
        if value:
            return value
        time.sleep(0.02)
    raise AssertionError("condition jamais atteinte")


class CostGuardBase(unittest.TestCase):
    auto_complete = False

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        static = Path(self.tmp.name) / "web"
        static.mkdir()
        (static / "index.html").write_text("ok", encoding="utf-8")
        self.db = str(Path(self.tmp.name) / "t.db")
        self.engine = SlowEngine(self.auto_complete)
        self.store = Store(self.db)
        self.store.add_user("alice", "Alice Fictive", PASSWORD_A)   # admin
        self.store.add_user("bruno", "Bruno Fictif", PASSWORD_B)
        self.app = App(self.store, HermesClient(self.engine.url, "cle-de-test"), static, False, SERVICE,
                       max_mission_usd=0.50, max_day_usd=5.00, max_month_usd=10.0, alert_usd=0.25,
                       watch_interval_s=0.03)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]
        self.alice = Client(self.port)
        self.alice.login("alice", PASSWORD_A)
        self.bruno = Client(self.port)
        self.bruno.login("bruno", PASSWORD_B)
        self.alice_user = self.store.check_password("alice", PASSWORD_A)
        self.bruno_user = self.store.check_password("bruno", PASSWORD_B)
        self.session_a = self.store.conversation_for(self.alice_user["id"])["hermes_session_id"]
        self.threads: list[threading.Thread] = []
        self.results: dict[str, tuple] = {}

    def tearDown(self):
        for run in self.engine.runs.values():
            if run["status"] == "running":
                run["status"] = "cancelled"
        for thread in self.threads:
            thread.join(10)
        self.server.shutdown()
        self.server.server_close()
        self.engine.close()
        self.store.close()
        self.tmp.cleanup()

    def chat_async(self, who, text, key):
        def go():
            self.results[key] = who.call("POST", "/api/chat", {"text": text})
        thread = threading.Thread(target=go, daemon=True)
        thread.start()
        self.threads.append(thread)
        return thread

    def end_event(self, key):
        raw = self.results[key][1]
        events = [json.loads(line[6:]) for line in raw.splitlines() if line.startswith("data: ")]
        return next(e for e in events if e["type"] == "end")

    def missions(self, who=None):
        return json.loads((who or self.alice).call("GET", "/api/missions")[1])


class SeuilEtPlafondTest(CostGuardBase):
    def test_seuil_franchi_avertit_sans_arreter_ni_mettre_en_pause(self):
        self.app.store.set_limits(self.alice_user["id"], alert_usd=0.01)
        thread = self.chat_async(self.alice, "analyse le dossier", "a")
        wait_for(lambda: self.engine.runs)
        self.engine.burn(self.session_a, 40_000, 2_000)   # 0,012 + 0,0024 = 0,0144 $ estimés
        wait_for(lambda: self.store.mission(1)["checkin"] == "alerte")
        time.sleep(0.2)
        self.assertEqual(self.engine.stopped, [], "le seuil n'arrête pas le moteur")
        mission = self.store.mission(1)
        self.assertEqual(mission["status"], "en_cours")
        self.assertEqual(len(self.engine.runs), 1, "aucune nouvelle exécution, aucune pause")
        self.engine.finish("run_1", "dossier analysé", 40_000, 2_000)
        thread.join(10)
        end = self.end_event("a")
        self.assertEqual(end["status"], "done")
        self.assertIn("dossier analysé", end["text"], "le résultat de la mission est livré")
        self.assertIn("seuil d'alerte", end["text"])
        self.assertIn("continue", end["text"])
        self.assertNotIn("arrêter", end["text"].lower().replace("l'arrêterait", ""))
        final = self.store.mission(1)
        self.assertEqual((final["status"], final["stop_reason"]), ("terminee", None))
        self.assertAlmostEqual(final["cost_usd"], 0.0144, places=6)
        listed = self.missions()["missions"][0]
        self.assertTrue(listed["seuil_franchi"])
        self.assertEqual(listed["source_cout"], "estimé")
        actions = [r["action"] for r in self.store.audit_rows(100)]
        self.assertEqual(actions.count("mission_seuil_franchi"), 1, "avertissement consigné une seule fois")

    def test_aucun_avertissement_sous_le_seuil(self):
        self.engine.auto_complete = True
        self.assertEqual(self.alice.call("POST", "/api/chat", {"text": "bonjour"})[0], 200)
        mission = self.store.mission(1)
        self.assertIsNone(mission["checkin"])
        self.assertFalse(self.missions()["missions"][0]["seuil_franchi"])
        self.assertNotIn("seuil d'alerte", self.store.messages(1)[-1]["content"])

    def test_une_reponse_apres_le_seuil_n_est_jamais_lue_comme_une_decision(self):
        """« continuer » / « arrêter » n'ont aucun statut spécial : c'est un message ordinaire pour le modèle."""
        self.app.store.set_limits(self.alice_user["id"], alert_usd=0.001)   # une exécution simulée coûte 0,0036 $
        self.engine.auto_complete = True
        self.alice.call("POST", "/api/chat", {"text": "analyse le dossier"})
        self.assertEqual(self.store.mission(1)["checkin"], "alerte")
        self.alice.call("POST", "/api/chat", {"text": "arrêter"})
        self.assertEqual(len(self.engine.runs), 2, "le message part au moteur comme tout autre")
        self.assertEqual(self.engine.inputs[1], "arrêter")

    def test_reglage_d_un_compte_ne_touche_pas_l_autre(self):
        self.app.store.set_limits(self.alice_user["id"], alert_usd=0.01)
        self.assertEqual(self.app.limits_for(self.alice_user["id"])[0], 0.01)
        self.assertEqual(self.app.limits_for(self.bruno_user["id"])[0], 0.25)   # défaut

    def test_plafond_dur_tient_meme_si_le_modele_ignore_tout(self):
        """Le « modèle » ne s'arrête jamais et ne reçoit aucune consigne de budget : seul le serveur peut l'arrêter."""
        self.app.store.set_limits(self.alice_user["id"], alert_usd=0.20)   # seuil réglé haut : le plafond dur parle seul
        self.app.max_mission_usd = 0.05
        thread = self.chat_async(self.alice, "mission sans fin", "a")
        wait_for(lambda: self.engine.runs)
        self.engine.burn(self.session_a, 200_000)          # 0,06 $ > 0,05 $
        thread.join(10)
        self.assertEqual(self.engine.stopped, ["run_1"])
        mission = self.store.mission(1)
        self.assertEqual((mission["status"], mission["stop_reason"]), ("arretee", "depassement_plafond"))
        self.assertGreaterEqual(mission["cost_usd"], 0.05)
        sent = " ".join(self.engine.inputs + [str(i) for i in self.engine.instructions])
        for word in ("plafond", "budget", "dollar", "$", "coût"):
            self.assertNotIn(word, sent)

    def test_arret_non_confirme_est_reessaye_et_journalise(self):
        self.app.max_mission_usd = 0.05
        self.engine.stop_works = False
        self.chat_async(self.alice, "mission sans fin", "a")
        wait_for(lambda: self.engine.runs)
        self.engine.burn(self.session_a, 200_000)
        wait_for(lambda: any(r["action"] == "mission_arret_plafond_non_confirme" for r in self.store.audit_rows(100)))
        self.engine.stop_works = True                       # le moteur répond enfin : le serveur réessaie seul
        wait_for(lambda: self.engine.stopped == ["run_1"])
        wait_for(lambda: self.store.mission(1)["status"] == "arretee")

    def test_sans_compteurs_de_session_le_cout_final_reste_estime(self):
        self.engine.auto_complete = True
        self.engine.sessions_api = False
        self.assertEqual(self.alice.call("POST", "/api/chat", {"text": "bonjour"})[0], 200)
        mission = self.store.mission(1)
        self.assertEqual(mission["status"], "terminee")
        self.assertEqual(mission["cost_source"], "estimé")
        self.assertAlmostEqual(mission["cost_usd"], costguard.estimate_usd(10_000, 500, 0.30, 1.20))


class PlafondMensuelTest(CostGuardBase):
    def _past_mission(self, user, cost):
        mid = self.store.start_mission(user["id"], 1, f"old{cost}", "ancienne")
        self.store.finish_mission(mid, "terminee", "ok", cost)
        return mid

    def test_plafond_mensuel_refuse_avant_tout_appel(self):
        self.store.set_limits(self.alice_user["id"], month_usd=0.05)
        self._past_mission(self.alice_user, 0.06)
        status, body, _ = self.alice.call("POST", "/api/chat", {"text": "encore une mission"})
        self.assertEqual(status, 429)
        self.assertIn("mensuel", json.loads(body)["error"])
        self.assertEqual(self.engine.runs, {})                         # le moteur n'a pas été appelé
        self.assertTrue(any(r["action"] == "chat_refusé_plafond_mensuel" for r in self.store.audit_rows(20)))

    def test_plafond_mensuel_est_par_compte(self):
        self.store.set_limits(self.alice_user["id"], month_usd=0.05)
        self._past_mission(self.alice_user, 0.06)
        self.engine.auto_complete = True
        self.assertEqual(self.bruno.call("POST", "/api/chat", {"text": "moi je peux"})[0], 200)

    def test_depense_du_mois_precedent_ne_compte_pas(self):
        self.store.set_limits(self.alice_user["id"], month_usd=0.05)
        mid = self._past_mission(self.alice_user, 0.06)
        self.store._run("UPDATE missions SET created_at = ? WHERE id = ?", (self.app.month_start() - 3600, mid))
        self.engine.auto_complete = True
        self.assertEqual(self.alice.call("POST", "/api/chat", {"text": "nouveau mois"})[0], 200)

    def test_le_reste_du_mois_arrete_aussi_une_mission_en_cours(self):
        self.store.set_limits(self.alice_user["id"], alert_usd=0.2, month_usd=0.08)
        self._past_mission(self.alice_user, 0.06)                      # reste 0,02 $ ce mois-ci
        thread = self.chat_async(self.alice, "mission longue", "a")
        wait_for(lambda: self.engine.runs)
        self.engine.burn(self.session_a, 80_000)                       # 0,024 $ > 0,02 $ restant
        thread.join(10)
        mission = self.store.mission(self.store.mission_for_run("run_1")["id"])
        self.assertEqual((mission["status"], mission["stop_reason"]), ("arretee", "plafond_mensuel"))

    def test_une_echeance_est_aussi_refusee_au_plafond_mensuel(self):
        self.store.set_limits(self.alice_user["id"], month_usd=0.05)
        self._past_mission(self.alice_user, 0.06)
        eid = self.store.add_engagement(self.alice_user["id"], "Dupont", "devis", "relancer", 1.0, "+0100",
                                        "demain", "certain", None)
        run_due_engagement(self.app, self.store.claim_due(time.time()))
        self.assertEqual(self.engine.runs, {})
        self.assertEqual(self.store.engagement(eid)["status"], "planifie")


class EstimationTest(CostGuardBase):
    auto_complete = True

    def _engagement(self, **kw):
        return self.store.add_engagement(self.alice_user["id"], "Dupont", "relance devis", "relancer",
                                         time.time() + 86400, "+0100", "demain", "certain", None, **kw)

    def listed(self):
        return json.loads(self.alice.call("GET", "/api/engagements")[1])["engagements"]

    def test_sans_historique_estimation_indisponible(self):
        self._engagement(repeat_days=7)
        estimate = self.listed()[0]["estimation"]
        self.assertFalse(estimate["disponible"])
        self.assertEqual(estimate["texte"], "estimation indisponible")

    def test_moyenne_des_passages_fois_frequence(self):
        eid = self._engagement(repeat_days=7)
        for cost in (0.02, 0.04):
            mid = self.store.start_mission(self.alice_user["id"], 1, f"r{cost}", "Échéance", engagement_id=eid)
            self.store.finish_mission(mid, "terminee", "ok", cost)
        estimate = self.listed()[0]["estimation"]
        self.assertTrue(estimate["disponible"])
        self.assertAlmostEqual(estimate["cout_passage"], 0.03)
        self.assertAlmostEqual(estimate["passages_mois"], 30 / 7, places=3)
        self.assertAlmostEqual(estimate["cout_mensuel"], 0.03 * 30 / 7, places=5)
        self.assertEqual(estimate["passages_mesures"], 2)

    def test_seuls_les_cinq_derniers_passages_comptent(self):
        eid = self._engagement(repeat_days=30)
        for cost in (9.0, 0.1, 0.1, 0.1, 0.1, 0.1):
            mid = self.store.start_mission(self.alice_user["id"], 1, f"r{time.time()}{cost}", "Échéance", engagement_id=eid)
            self.store.finish_mission(mid, "terminee", "ok", cost)
        self.assertAlmostEqual(self.listed()[0]["estimation"]["cout_mensuel"], 0.1)

    def test_un_passage_reel_nourrit_l_estimation_et_prepare_le_suivant(self):
        eid = self._engagement(repeat_days=7)
        self.store._run("UPDATE engagements SET due_at = ? WHERE id = ?", (time.time() - 5, eid))
        real_usage_status = self.app.usage_status

        def usage_with_draft(hermes, run_id):
            # L'agent a préparé son brouillon pendant l'exécution : l'engagement passe à « pret ».
            self.store._run("UPDATE engagements SET status = 'pret' WHERE id = ?", (eid,))
            return real_usage_status(hermes, run_id)
        self.app.usage_status = usage_with_draft
        run_due_engagement(self.app, self.store.claim_due(time.time()))
        mission = self.store.mission_for_run("run_1")
        self.assertEqual(mission["engagement_id"], eid)
        self.assertEqual(mission["status"], "terminee")
        self.assertAlmostEqual(mission["cost_usd"], costguard.estimate_usd(10_000, 500, 0.30, 1.20))
        rows = self.store.engagements(self.alice_user["id"])
        self.assertEqual(len(rows), 2)                                  # le passage suivant est planifié
        nxt = next(r for r in rows if r["id"] != eid)
        self.assertEqual((nxt["status"], nxt["series_id"], nxt["repeat_days"]), ("planifie", eid, 7))
        self.assertGreater(nxt["due_at"], time.time())
        estimate = next(e for e in self.listed() if e["id"] == nxt["id"])["estimation"]   # série commune
        self.assertTrue(estimate["disponible"])

    def test_engagement_unique_sans_repetition(self):
        eid = self._engagement()
        mid = self.store.start_mission(self.alice_user["id"], 1, "r1", "Échéance", engagement_id=eid)
        self.store.finish_mission(mid, "terminee", "ok", 0.05)
        estimate = self.listed()[0]["estimation"]
        self.assertAlmostEqual(estimate["cout_mensuel"], 0.05)          # échéance dans le mois : un passage

    def test_repetition_invalide_refusee(self):
        for bad in (0, -3, 400, "7", 1.5, True):
            status, body = self._record(bad)
            self.assertEqual(status, 400, (bad, body))
        status, body = self._record(7)
        self.assertEqual(status, 201, body)
        self.assertEqual(self.listed()[0]["repetition_jours"], 7)

    def _record(self, repeat):
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        payload = {"client": "Dupont", "sujet": "devis", "decision": "relancer",
                   "echeance": "2027-01-13T09:00:00+01:00", "certitude": "certain", "repetition_jours": repeat}
        conn.request("POST", "/internal/engagements", json.dumps(payload),
                     {"X-Arpagona-Service": SERVICE, "X-Hermes-Session": self.session_a,
                      "Content-Type": "application/json"})
        resp = conn.getresponse()
        out = resp.status, json.loads(resp.read().decode() or "{}")
        conn.close()
        return out


class ReglagesAdminTest(CostGuardBase):
    def test_admin_regle_et_les_reglages_persistent_apres_redemarrage(self):
        status, body, _ = self.alice.call("POST", "/api/couts", {
            "compte": "bruno", "seuil_alerte": 0.10, "plafond_mois": 3.0,
            "tarif_in_usd_mtok": 0.5, "tarif_out_usd_mtok": 2.0})
        self.assertEqual(status, 200, body)
        view = json.loads(body)
        self.assertEqual((view["seuil_alerte"], view["plafond_mois"]), (0.10, 3.0))
        reopened = Store(self.db)                                       # nouvelle connexion = redémarrage
        try:
            self.assertEqual(reopened.get_limits(self.bruno_user["id"]), (0.10, 3.0))
            self.assertEqual(reopened.get_setting("tarif_in_usd_mtok"), "0.5")
        finally:
            reopened.close()
        self.assertEqual(self.app.tarifs(), (0.5, 2.0))
        mine = json.loads(self.bruno.call("GET", "/api/couts")[1])      # le membre lit ses propres réglages
        self.assertEqual((mine["seuil_alerte"], mine["plafond_mois"]), (0.10, 3.0))
        self.assertNotIn("comptes", mine)
        listing = json.loads(self.alice.call("GET", "/api/couts")[1])
        self.assertEqual({c["compte"] for c in listing["comptes"]}, {"alice", "bruno"})

    def test_membre_ne_regle_rien(self):
        status, _, _ = self.bruno.call("POST", "/api/couts", {"seuil_alerte": 5.0})
        self.assertEqual(status, 403)
        status, _, _ = self.bruno.call("POST", "/api/couts", {"compte": "alice", "plafond_mois": 99.0})
        self.assertEqual(status, 403)
        self.assertEqual(self.store.get_limits(self.alice_user["id"]), (None, None))

    def test_valeurs_invalides_refusees_jamais_illimite(self):
        for field, bad in (("seuil_alerte", 0), ("seuil_alerte", -1), ("plafond_mois", 0), ("plafond_mois", "10"),
                           ("plafond_mois", True), ("plafond_mois", None), ("plafond_mois", 10 ** 9),
                           ("tarif_in_usd_mtok", -1), ("seuil_alerte", float("nan")), ("plafond_mois", float("inf"))):
            status, body, _ = self.alice.call("POST", "/api/couts", {"compte": "bruno", field: bad})
            self.assertEqual(status, 400, (field, bad, body))
        self.assertEqual(self.store.get_limits(self.bruno_user["id"]), (None, None))
        self.assertEqual(self.alice.call("POST", "/api/couts", {"compte": "bruno"})[0], 400)
        self.assertEqual(self.alice.call("POST", "/api/couts", {"compte": "inconnu", "plafond_mois": 1})[0], 404)

    def test_seuil_superieur_au_plafond_dur_refuse(self):
        status, body, _ = self.alice.call("POST", "/api/couts", {"compte": "bruno", "seuil_alerte": 0.60})
        self.assertEqual(status, 400)
        self.assertIn("plafond", json.loads(body)["error"])

    def test_non_connecte_refuse(self):
        anonymous = Client(self.port)
        self.assertEqual(anonymous.call("GET", "/api/couts")[0], 401)
        self.assertEqual(anonymous.call("POST", "/api/couts", {"plafond_mois": 1})[0], 401)

    def test_migration_d_une_base_existante(self):
        """Une base d'avant ce changement s'ouvre, garde ses missions et reçoit les nouvelles colonnes."""
        import sqlite3
        legacy = str(Path(self.tmp.name) / "legacy.db")
        shutil_db = sqlite3.connect(legacy)
        shutil_db.executescript("""
            CREATE TABLE users (id INTEGER PRIMARY KEY, login TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL,
                pw_salt BLOB NOT NULL, pw_hash BLOB NOT NULL, created_at REAL NOT NULL, role TEXT NOT NULL DEFAULT 'membre');
            CREATE TABLE missions (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, conversation_id INTEGER NOT NULL,
                run_id TEXT, title TEXT NOT NULL, status TEXT NOT NULL, created_at REAL NOT NULL, ended_at REAL,
                cost_usd REAL, result TEXT, stop_reason TEXT);
            CREATE TABLE engagements (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, client TEXT NOT NULL,
                subject TEXT NOT NULL, decision TEXT NOT NULL, due_at REAL NOT NULL, due_tz TEXT NOT NULL,
                due_expression TEXT NOT NULL, source_message_id INTEGER, confidence TEXT NOT NULL, status TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0, last_attempt_at REAL, created_at REAL NOT NULL);
            INSERT INTO users VALUES (1,'old','Old',x'00',x'00',1,'admin');
            INSERT INTO missions VALUES (1,1,1,'r','ancienne','terminee',1,2,0.01,'ok',NULL);
            INSERT INTO engagements VALUES (1,1,'c','s','d',5,'+0100','e',NULL,'certain','planifie',0,NULL,1);
        """)
        shutil_db.commit()
        shutil_db.close()
        migrated = Store(legacy)
        try:
            mission = migrated.mission(1)
            self.assertEqual((mission["cost_usd"], mission["checkin"]), (0.01, None))
            self.assertEqual(migrated.engagement(1)["series_id"], 1)
            self.assertAlmostEqual(migrated.cost_since(0), 0.01)
        finally:
            migrated.close()


class CostguardUnitTest(unittest.TestCase):
    def test_estimation_depuis_les_jetons(self):
        self.assertAlmostEqual(costguard.estimate_usd(1_000_000, 1_000_000, 0.30, 1.20), 1.50)
        self.assertEqual(costguard.estimate_usd(0, 0, 0.3, 1.2), 0.0)
        self.assertGreater(costguard.estimate_usd(1, 0, 0.3, 1.2), 0.0)       # arrondi vers le haut

    def test_cout_fournisseur_prime_sinon_estime_sinon_inconnu(self):
        self.assertEqual(costguard.run_cost({"cost_usd": 0.02, "input_tokens": 9}, 0.3, 1.2), (0.02, "fournisseur"))
        self.assertEqual(costguard.run_cost({"input_tokens": 1_000_000, "output_tokens": 0}, 0.3, 1.2),
                         (0.3, "estimé"))
        self.assertEqual(costguard.run_cost({}, 0.3, 1.2), (None, None))
        self.assertEqual(costguard.run_cost({"cost_usd": float("nan")}, 0.3, 1.2), (None, None))
        self.assertEqual(costguard.run_cost({"cost_usd": True}, 0.3, 1.2), (None, None))
        self.assertEqual(costguard.run_cost({"input_tokens": -5, "output_tokens": 1}, 0.3, 1.2), (None, None))

    def test_texte_d_alerte_non_bloquant(self):
        text = costguard.alert_text(0.31, 0.25, 0.5)
        self.assertIn("0.3100", text)
        self.assertIn("continue", text)
        self.assertNotIn("Répondez", text)

    def test_estimation_mensuelle_cas_limites(self):
        self.assertIsNone(costguard.monthly_estimate([], 7, True))
        self.assertEqual(costguard.monthly_estimate([0.1], None, False)["cout_mensuel"], 0.0)
        self.assertTrue(math.isclose(costguard.monthly_estimate([0.1], 30, True)["cout_mensuel"], 0.1))

    def test_compteurs_de_session_du_client(self):
        engine = SlowEngine()
        try:
            client = HermesClient(engine.url, "cle-de-test")
            self.assertEqual(client.session_counters("inconnue"), {"input": 0, "output": 0})   # 404 = zéros
            engine.sessions["s"] = [12, 3]
            self.assertEqual(client.session_counters("s"), {"input": 12, "output": 3})
        finally:
            engine.close()
        self.assertIsNone(HermesClient("http://127.0.0.1:9", "k", timeout_s=1).session_counters("s"))  # injoignable


class ClotureConcurrenteTest(unittest.TestCase):
    """Deux clôtures concurrentes de la même mission : une seule l'emporte, l'avertissement de seuil ne se perd pas."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(str(Path(self.tmp.name) / "t.db"))
        self.uid = self.store.add_user("alice", "Alice Fictive", PASSWORD_A)
        self.cid = self.store.conversation_for(self.uid)["id"]

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _app(self, cout=0.0144, seuil=0.01):
        app = App.__new__(App)
        app.store = self.store
        app.hermes = object()
        app.max_mission_usd = 0.50
        app.usage_status = lambda *a: ("completed", {}, "dossier analysé", cout, "estimé")
        app.limits_for = lambda *a: (seuil, None)
        app.hard_limit = lambda *a: (None, None)
        app.drain_queue = lambda *a: None
        return app

    def test_deux_clotures_concurrentes_ne_perdent_pas_l_avertissement(self):
        mid = self.store.start_mission(self.uid, self.cid, "run", "fictive")
        msg = self.store.add_message(self.cid, "assistant", "", "pending", "run")
        app = self._app()
        ecriture = self.store.settle_message
        premier_prete = threading.Event()
        second_ecrit = threading.Event()

        def synchronise(*args, **kwargs):
            if threading.current_thread().name == "premier":
                premier_prete.set()
                if not second_ecrit.wait(5):
                    raise TimeoutError("second absent")
            ecriture(*args, **kwargs)
            if threading.current_thread().name == "second":
                second_ecrit.set()

        self.store.settle_message = synchronise
        erreurs = []

        def travail():
            try:
                app.settle_from_engine(msg, "run", app.hermes)
            except Exception as exc:  # noqa: BLE001 - le test doit voir toute erreur du thread
                erreurs.append(repr(exc))

        a = threading.Thread(target=travail, name="premier")
        b = threading.Thread(target=travail, name="second")
        a.start()
        self.assertTrue(premier_prete.wait(5), "la première clôture doit atteindre l'écriture du message")
        b.start()
        a.join(10)
        b.join(10)
        self.assertFalse(a.is_alive() or b.is_alive(), "aucun thread bloqué")
        self.assertEqual(erreurs, [])
        self.assertEqual(self.store.mission(mid)["status"], "terminee")
        contenu = self.store.message_by_id(msg)["content"]
        self.assertIn("dossier analysé", contenu)
        self.assertIn("seuil d'alerte", contenu, "l'avertissement de seuil reste dans la réponse enregistrée")
        self.assertEqual(self.store.message_by_id(msg)["status"], "done")
        actions = [r["action"] for r in self.store.audit_rows(100)]
        self.assertEqual(actions.count("mission_fin"), 1, "une seule clôture journalisée")
        self.assertEqual(actions.count("mission_seuil_franchi"), 1, "un seul avertissement journalisé")

    def test_enregistrement_apres_cloture_garde_l_avertissement(self):
        """La clôture a déjà eu lieu (surveillance) : l'autre voie qui enregistre la réponse n'efface pas l'alerte."""
        mid = self.store.start_mission(self.uid, self.cid, "run", "fictive")
        msg = self.store.add_message(self.cid, "assistant", "", "pending", "run")
        app = self._app()
        self.assertIsNotNone(app.close_run(self.store.mission(mid), "completed", "dossier analysé",
                                           0.0144, "estimé", app.hermes))
        app.settle_from_engine(msg, "run", app.hermes)
        self.assertIn("seuil d'alerte", self.store.message_by_id(msg)["content"])

    def test_sans_seuil_aucun_avertissement(self):
        mid = self.store.start_mission(self.uid, self.cid, "run", "fictive")
        msg = self.store.add_message(self.cid, "assistant", "", "pending", "run")
        app = self._app(cout=0.004, seuil=0.25)
        app.settle_from_engine(msg, "run", app.hermes)
        self.assertEqual(self.store.message_by_id(msg)["content"], "dossier analysé")
        self.assertEqual(self.store.mission(mid)["status"], "terminee")


class ArretSurveillantsTest(unittest.TestCase):
    """Fermer SQLite arrête d'abord les surveillants (threads cout-N) : arrêt borné, aucune exception de thread."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        static = root / "web"
        static.mkdir()
        (static / "index.html").write_text("ok", encoding="utf-8")
        self.db = str(root / "t.db")
        self.store = Store(self.db)
        self.uid = self.store.add_user("alice", "Alice Fictive", PASSWORD_A)
        self.cid = self.store.conversation_for(self.uid)["id"]
        self.static = static
        self.errors: list = []
        self.old_hook = threading.excepthook

        def hook(args):
            self.errors.append((args.thread.name if args.thread else "?", repr(args.exc_value)))

        threading.excepthook = hook

    def tearDown(self):
        threading.excepthook = self.old_hook
        self.store.close()
        self.tmp.cleanup()

    def _new_app(self, hermes):
        return App(self.store, hermes, self.static, False, SERVICE, watch_interval_s=0.02)

    def test_fermeture_sqlite_arrete_les_surveillants_sans_exception_de_thread(self):
        """Reproduction du défaut : la base se ferme pendant que cout-N interroge encore SQLite."""
        app = self._new_app(HermesClient("http://127.0.0.1:9", "cle-de-test", timeout_s=0.2))
        mid = self.store.start_mission(self.uid, self.cid, "run-a130", "fictive")
        app.start_watch(mid, app.hermes)
        wait_for(lambda: any(t.name == f"cout-{mid}" for t in threading.enumerate()))
        debut = time.time()
        self.store.close()
        self.assertLess(time.time() - debut, 3.0, "l'arrêt des surveillants doit être borné")
        self.assertEqual(app.stop_watchers(), 0, "aucun surveillant vivant après l'arrêt")
        wait_for(lambda: not any(t.name == f"cout-{mid}" for t in threading.enumerate()))
        time.sleep(0.1)
        self.assertEqual(self.errors, [], f"exception de thread après fermeture de SQLite : {self.errors}")

    def test_relance_api_apres_arret_des_surveillants_sans_exception(self):
        """Relance : base rouverte, nouveau serveur, la mission en cours est surveillée et réglée sans exception."""
        app = self._new_app(HermesClient("http://127.0.0.1:9", "cle-de-test", timeout_s=0.2))
        mid = self.store.start_mission(self.uid, self.cid, "run-relance", "fictive")
        msg = self.store.add_message(self.cid, "assistant", "", "pending", "run-relance")
        app.start_watch(mid, app.hermes)
        wait_for(lambda: any(t.name == f"cout-{mid}" for t in threading.enumerate()))
        self.assertEqual(app.stop_watchers(), 0)
        self.store.close()

        class MoteurFini:
            def run_status(self, run_id):
                return {"status": "completed", "output": "dossier analysé", "usage": {}}

            def session_counters(self, session_id):
                return {"input": 0, "output": 0}

        self.store = Store(self.db)
        app2 = self._new_app(MoteurFini())
        self.assertEqual(app2.resume_watchers(), 1, "la mission en cours est reprise")
        wait_for(lambda: self.store.mission(mid)["status"] == "terminee")
        wait_for(lambda: self.store.message_by_id(msg)["status"] == "done")
        self.assertIn("dossier analysé", self.store.message_by_id(msg)["content"])
        time.sleep(0.1)
        self.assertEqual(self.errors, [], f"exception de thread pendant la relance : {self.errors}")


if __name__ == "__main__":
    unittest.main()
