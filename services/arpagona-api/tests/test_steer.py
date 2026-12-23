"""Composeur jamais bloqué : un message écrit pendant un tour est injecté (steer) ou mis en file, jamais 409."""
import json
import time
import unittest

import test_api as helpers


class SteerTest(unittest.TestCase):
    setUp = helpers.ApiTest.setUp
    tearDown = helpers.ApiTest.tearDown

    def client(self, login="alice", password=helpers.PASSWORD_A):
        c = helpers.Client(self.port)
        self.assertEqual(c.login(login, password), 200)
        return c

    def uid(self, login="alice", password=helpers.PASSWORD_A):
        return self.store.check_password(login, password)["id"]

    def seed_pending(self, login="alice", password=helpers.PASSWORD_A, run="run_zz"):
        conv = self.store.conversation_for(self.uid(login, password))
        self.store.add_message(conv["id"], "user", "tâche longue", "done")
        mid = self.store.add_message(conv["id"], "assistant", "", "pending", run)
        self.store.start_mission(self.uid(login, password), conv["id"], run, "tâche longue")
        self.engine.runs[run] = "résultat"
        self.engine.status[run] = "running"
        return conv, mid

    def post(self, c, text):
        status, raw = c.call("POST", "/api/chat", {"text": text})[:2]
        return status, raw

    def test_steer_accepte_200_sans_409(self):
        c = self.client()
        conv, _ = self.seed_pending()
        status, raw = self.post(c, "en fait, ajoute un point")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["state"], "steered")
        self.assertEqual(self.engine.steered, [("run_zz", "en fait, ajoute un point")])
        self.assertEqual(self.engine.sessions, [], "aucun nouveau run")
        texts = [m["content"] for m in self.store.messages(conv["id"]) if m["role"] == "user"]
        self.assertIn("en fait, ajoute un point", texts)
        self.assertEqual(len(self.store._all("SELECT * FROM missions", ())), 1)
        self.assertTrue(self.store._all("SELECT * FROM audit WHERE action = 'chat_steer'", ()))

    def test_steer_refuse_file_puis_execution_un_recu(self):
        c = self.client()
        conv, mid = self.seed_pending()
        self.engine.steer_accept = False
        status, raw = self.post(c, "suite à traiter")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["state"], "queued")
        self.assertEqual(len(self.store.queued_messages(conv["id"])), 1)
        queued = json.loads(c.call("GET", "/api/conversation")[1])["queued"]
        self.assertEqual(queued[0]["text"], "suite à traiter")
        # le tour en cours se termine : la file part toute seule
        self.engine.tools = ["terminal"]
        self.engine.status["run_zz"] = "completed"
        deadline = time.time() + 5
        while time.time() < deadline and not self.engine.sessions:
            json.loads(c.call("GET", "/api/conversation")[1])
            time.sleep(0.1)
        self.assertEqual(len(self.engine.sessions), 1)
        self.assertEqual(self.store.queued_messages(conv["id"]), [])
        data = json.loads(c.call("GET", "/api/conversation")[1])
        data = json.loads(c.call("GET", "/api/conversation")[1])  # règle le second tour
        self.assertEqual(data["queued"], [])
        missions = self.store._all("SELECT * FROM missions ORDER BY id", ())
        self.assertEqual(len(missions), 2, "une mission (un reçu) par tour")
        self.assertEqual(len({m["run_id"] for m in missions}), 2)
        self.assertEqual([m["status"] for m in missions], ["terminee", "terminee"])
        self.assertIsNotNone(self.app.receipt_for(missions[1]), "le tour lancé depuis la file a son reçu (outils suivis)")
        self.assertEqual(len(self.store.mission_tools(missions[1]["id"])), 1)
        self.assertEqual(len([m for m in data["messages"] if m["text"] == "suite à traiter"]), 1)

    def test_plafond_jour_429_inchange(self):
        c = self.client()
        self.seed_pending()
        self.app.max_day_usd = 0.001
        self.store.audit  # noqa
        self.store.start_mission(self.uid(), self.store.conversation_for(self.uid())["id"], "run_old", "x")
        self.store.finish_mission(self.store.mission_for_run("run_old")["id"], "terminee", "", 1.0)
        status, _ = self.post(c, "encore")
        self.assertEqual(status, 429)
        self.assertEqual(self.engine.steered, [])

    def test_commande_pendant_tour_reste_409(self):
        c = self.client()
        self.seed_pending()
        self.assertEqual(self.post(c, "/new")[0], 409)

    def test_cloisonnement_par_compte(self):
        a = self.client()
        b = self.client("bruno", helpers.PASSWORD_B)
        self.seed_pending()
        status, raw = self.post(b, "message de bruno")
        self.assertEqual(status, 200)
        self.assertNotIn("steered", raw, "bruno n'a aucun tour en cours : il lance son propre run")
        self.assertEqual(self.engine.steered, [])
        self.assertEqual(len(self.engine.sessions), 1)

    def test_file_pleine(self):
        c = self.client()
        self.seed_pending()
        self.engine.steer_accept = False
        for i in range(5):
            self.assertEqual(self.post(c, f"m{i}")[0], 200)
        self.assertEqual(self.post(c, "m5")[0], 429)


if __name__ == "__main__":
    unittest.main()
