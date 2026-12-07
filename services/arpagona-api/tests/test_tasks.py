"""Tâches de fond du chat (Fil vivant T2, portage Atlas) : lancement, question, reprise, arrêt, redémarrage,
et surtout cloisonnement par compte : un compte ne voit, ne répond, n'arrête jamais la tâche d'un autre.

Deux comptes, deux faux moteurs, deux jetons d'outils (mode « agents personnels »).
"""
import http.client
import json
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from arpagona_api.agents import AgentProfile, AgentRegistry
from arpagona_api.hermes import HermesClient
from arpagona_api.server import App, make_handler
from arpagona_api.store import Store
from test_api import Client, FakeEngine

PW = {"alice": "mot-de-passe-alice-1", "bruno": "mot-de-passe-bruno-1"}
TOKENS = {"alice": "outils-alice", "bruno": "outils-bruno"}


def wait_for(check, timeout=6.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.05)
    return check()


class TasksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "web").mkdir()
        (root / "web" / "index.html").write_text("<title>x</title>", encoding="utf-8")
        self.engines = {"alice": FakeEngine(), "bruno": FakeEngine()}
        for i in range(100):  # identifiants d'exécution distincts entre les deux faux moteurs
            self.engines["bruno"].runs[f"pad_{i}"] = ""
        self.db = str(root / "t.db")
        self.store = Store(self.db)
        for login, password in PW.items():
            self.store.add_user(login, login.capitalize(), password)
        self.start_app()

    def start_app(self):
        profiles = {login: AgentProfile(login, HermesClient(self.engines[login].url, "cle-de-test"), TOKENS[login])
                    for login in PW}
        self.app = App(self.store, HermesClient("http://127.0.0.1:9", "cle"), Path(self.tmp.name) / "web", False,
                       watch_interval_s=0.2)
        self.app.agents = AgentRegistry(profiles)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        for engine in self.engines.values():
            engine.server.shutdown()
            engine.server.server_close()
        self.store.close()
        self.tmp.cleanup()

    # --- aides ------------------------------------------------------------------
    def client(self, login):
        c = Client(self.port)
        self.assertEqual(c.login(login, PW[login]), 200)
        return c

    def uid(self, login):
        return self.store.user_by_login(login)["id"]

    def session(self, login):
        return self.store.conversation_for(self.uid(login))["hermes_session_id"]

    def internal(self, method, path, body=None, *, login="alice", session=None, token=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        headers = {"X-Arpagona-Service": token or TOKENS[login],
                   "X-Hermes-Session": self.session(login) if session is None else session,
                   "Content-Type": "application/json"}
        conn.request(method, path, json.dumps(body) if body is not None else None, headers)
        resp = conn.getresponse()
        out = resp.status, json.loads(resp.read().decode() or "{}")
        conn.close()
        return out

    def launch(self, login="alice", title="Veille prix", brief="Compare trois prix", running=True):
        c = self.client(login)
        c.call("POST", "/api/chat", {"text": f"Lance {title}"})
        self.engines[login].next_status = "running" if running else None
        status, body = self.internal("POST", "/internal/tasks", {
            "titre": title, "condition_fin": "tableau de trois prix", "brief": brief}, login=login)
        self.engines[login].next_status = None
        self.assertEqual(status, 200, body)
        return body["id"], c

    def tasks(self, c):
        return json.loads(c.call("GET", "/api/tasks")[1])

    def run_of(self, task_id, login="alice"):
        return self.store.task(task_id, self.uid(login))["run_id"]

    # --- cycle de vie -----------------------------------------------------------
    def test_lancement_session_propre_mission_et_pastille(self):
        task_id, c = self.launch()
        task = self.store.task(task_id, self.uid("alice"))
        self.assertEqual(task["hermes_session_id"], f"arpagona-task-{task_id}")
        self.assertEqual(self.engines["alice"].sessions[-1], f"arpagona-task-{task_id}")
        self.assertIn("tableau de trois prix", self.engines["alice"].instructions[-1])
        origin = self.store.message_by_id(task["origin_message_id"])
        self.assertEqual((origin["role"], origin["content"]), ("user", "Lance Veille prix"))
        mission = self.store.mission_for_run(task["run_id"])
        self.assertEqual(mission["task_id"], task_id)
        self.assertEqual(mission["status"], "en_cours")
        listing = self.tasks(c)
        self.assertEqual((listing["en_cours"], listing["attendent"]), (1, 0))
        conv = json.loads(c.call("GET", "/api/conversation")[1])
        self.assertEqual(conv["tasks"][0]["origine"], task["origin_message_id"])
        self.assertEqual(self.engines["bruno"].sessions, [])

    def test_deux_taches_en_parallele_et_chat_continue(self):
        a, c = self.launch(title="Tâche A", brief="travail A")
        b, _ = self.launch(title="Tâche B", brief="travail B")
        self.assertNotEqual(self.run_of(a), self.run_of(b))
        self.assertEqual(self.tasks(c)["en_cours"], 2)
        status, raw, _ = c.call("POST", "/api/chat", {"text": "Et pendant ce temps, bonjour"})
        self.assertEqual(status, 200)
        self.assertIn('"status": "done"', raw)
        self.assertEqual(self.tasks(c)["en_cours"], 2, "le chat n'a touché à aucune tâche")

    def test_fin_de_tache_resultat_dans_le_fil_et_cout(self):
        task_id, c = self.launch()
        self.engines["alice"].tools = ["web_search"]
        run = self.run_of(task_id)
        self.engines["alice"].runs[run] = "Prix : 10, 12, 15"
        self.engines["alice"].status[run] = "completed"
        task = wait_for(lambda: (t := self.store.task(task_id, self.uid("alice")))["status"] == "terminee" and t)
        self.assertEqual(task["result"], "Prix : 10, 12, 15")
        conv = json.loads(c.call("GET", "/api/conversation")[1])
        done = [m for m in conv["messages"] if m["task"] == task_id and m["role"] == "assistant"]
        self.assertEqual(len(done), 1)
        self.assertIn("Prix : 10, 12, 15", done[0]["text"])
        fiche = json.loads(c.call("GET", f"/api/tasks/show?id={task_id}")[1])
        self.assertEqual(fiche["statut"], "terminee")
        self.assertAlmostEqual(fiche["cout"], 0.0025)
        self.assertEqual(self.store.mission_for_run(run)["status"], "terminee")

    # --- clôture : un plan incomplet n'est jamais « terminée » ---------------------------------------------------
    def publish_plan(self, task_id, done, total=6, login="alice"):
        plan = {"steps": [{"label": f"étape {i}", "done": i <= done} for i in range(1, total + 1)], "next": ""}
        status, _ = self.internal("POST", "/internal/tasks/progress", plan, login=login, session=f"arpagona-task-{task_id}")
        self.assertEqual(status, 200)

    def finish_run(self, task_id, text="Résumé", login="alice"):
        run = self.run_of(task_id, login)
        self.engines[login].runs[run] = text
        self.engines[login].status[run] = "completed"

    def test_sortie_propre_a_4_sur_6_reste_ouverte_et_nomme_le_reste(self):
        task_id, c = self.launch()
        self.publish_plan(task_id, 4)
        self.finish_run(task_id, "Contrôle visuel NON FAIT")
        wait_for(lambda: self.store.task(task_id, self.uid("alice"))["status"] == "attend")
        task = self.store.task(task_id, self.uid("alice"))
        self.assertEqual(task["status"], "attend", dict(task))
        self.assertIn("4/6", task["question"]); self.assertIn("étape 6", task["question"])
        time.sleep(0.6)
        self.assertEqual(self.store.task(task_id, self.uid("alice"))["status"], "attend")   # pas de reprise automatique
        conv = json.loads(c.call("GET", "/api/conversation")[1])
        texts = [m["text"] for m in conv["messages"] if m["task"] == task_id and m["role"] == "assistant"]
        self.assertEqual(len(texts), 1); self.assertNotIn("est terminée", texts[0]); self.assertNotIn("✅", texts[0])
        fiche = json.loads(c.call("GET", f"/api/tasks/show?id={task_id}")[1])
        self.assertEqual(fiche["statut"], "attend")

    def test_plan_complet_ou_absent_se_termine_comme_avant(self):
        a, c = self.launch(title="A")
        self.publish_plan(a, 6)
        self.finish_run(a, "Tout est fait")
        self.assertTrue(wait_for(lambda: self.store.task(a, self.uid("alice"))["status"] == "terminee"))
        b, _ = self.launch(title="B")
        self.finish_run(b, "Sans plan")
        self.assertTrue(wait_for(lambda: self.store.task(b, self.uid("alice"))["status"] == "terminee"))

    def test_fin_sans_resume_de_l_agent_repli_lisible(self):
        task_id, c = self.launch()
        run = self.run_of(task_id)
        self.engines["alice"].runs[run] = ""
        self.engines["alice"].status[run] = "completed"
        task = wait_for(lambda: (t := self.store.task(task_id, self.uid("alice")))["status"] == "terminee" and t)
        self.assertIn("sans compte rendu", task["result"])
        conv = json.loads(c.call("GET", "/api/conversation")[1])
        done = [m for m in conv["messages"] if m["task"] == task_id and m["role"] == "assistant"]
        self.assertIn("sans compte rendu", done[0]["text"])
        fiche = json.loads(c.call("GET", f"/api/tasks/show?id={task_id}")[1])
        self.assertIn("sans compte rendu", fiche["resultat"])

    def test_question_puis_reponse_reprend_la_meme_session(self):
        task_id, c = self.launch()
        session = f"arpagona-task-{task_id}"
        status, body = self.internal("POST", "/internal/tasks/question", {"question": "Bleu ou rouge ?"},
                                     session=session)
        self.assertEqual((status, body["statut"]), (200, "attend"))
        listing = self.tasks(c)
        self.assertEqual((listing["en_cours"], listing["attendent"]), (0, 1))
        self.assertEqual(listing["tasks"][0]["question"], "Bleu ou rouge ?")
        conv = json.loads(c.call("GET", "/api/conversation")[1])
        self.assertTrue([m for m in conv["messages"] if m["task"] == task_id and "Bleu ou rouge" in m["text"]])
        # le tour précédent finit : la tâche reste en attente (pas « terminée »)
        run1 = self.run_of(task_id)
        self.engines["alice"].status[run1] = "completed"
        wait_for(lambda: self.store.mission_for_run(run1)["status"] == "terminee")
        self.assertEqual(self.store.task(task_id, self.uid("alice"))["status"], "attend")
        # le tour de chat suivant reçoit la liste des tâches ouvertes et leur question
        c.call("POST", "/api/chat", {"text": "rouge"})
        self.assertIn(f"#{task_id}", self.engines["alice"].instructions[-1])
        self.assertIn("Bleu ou rouge ?", self.engines["alice"].instructions[-1])
        before = len(self.engines["alice"].sessions)
        self.engines["alice"].next_status = "running"
        status, raw, _ = c.call("POST", "/api/tasks/reply", {"id": task_id, "text": "rouge"})
        self.assertEqual(status, 200, raw)
        self.assertEqual(self.engines["alice"].sessions[before:], [session], "reprise de la MÊME session")
        self.assertEqual(self.engines["alice"].keys[-1], f"arpagona-{session}-run-2", "clé d'idempotence par reprise")
        self.assertIn(f"arpagona-{session}-run-1", self.engines["alice"].keys)
        self.assertEqual(self.store.task(task_id, self.uid("alice"))["status"], "en_cours")
        self.assertNotEqual(self.run_of(task_id), run1)
        # la réponse est dans le fil, rattachée à la tâche
        conv = json.loads(c.call("GET", "/api/conversation")[1])
        self.assertTrue([m for m in conv["messages"] if m["task"] == task_id and m["role"] == "user"
                         and m["text"] == "rouge"])
        # fin du second run : tâche terminée
        self.engines["alice"].status[self.run_of(task_id)] = "completed"
        self.assertTrue(wait_for(lambda: self.store.task(task_id, self.uid("alice"))["status"] == "terminee"))

    def test_reponse_ciblee_par_l_agent_du_chat(self):
        a, c = self.launch(title="A")
        b, _ = self.launch(title="B")
        for tid in (a, b):
            self.internal("POST", "/internal/tasks/question", {"question": f"Q{tid} ?"},
                          session=f"arpagona-task-{tid}")
            self.engines["alice"].status[self.run_of(tid)] = "completed"
        wait_for(lambda: all(self.store.mission_for_run(self.run_of(t))["status"] == "terminee" for t in (a, b)))
        self.engines["alice"].next_status = "running"
        status, body = self.internal("POST", "/internal/tasks/reply", {"id": b, "reponse": "oui B"})
        self.assertEqual(status, 200, body)
        self.assertEqual(self.engines["alice"].sessions[-1], f"arpagona-task-{b}")
        self.assertEqual(self.store.task(a, self.uid("alice"))["status"], "attend", "A reste en attente")
        self.assertEqual(self.store.task(b, self.uid("alice"))["status"], "en_cours")
        self.assertEqual(self.internal("POST", "/internal/tasks/reply", {"id": b, "reponse": "x"})[0], 409)

    def test_reponse_pendant_que_le_tour_precedent_court_encore_409(self):
        task_id, c = self.launch()
        self.internal("POST", "/internal/tasks/question", {"question": "?"}, session=f"arpagona-task-{task_id}")
        status, raw, _ = c.call("POST", "/api/tasks/reply", {"id": task_id, "text": "vite"})
        self.assertEqual(status, 409)
        self.assertEqual(self.store.task(task_id, self.uid("alice"))["status"], "attend")

    def test_stop(self):
        task_id, c = self.launch()
        status, raw, _ = c.call("POST", "/api/tasks/stop", {"id": task_id})
        self.assertEqual(status, 200, raw)
        self.assertIn(self.run_of(task_id), self.engines["alice"].stopped)
        self.assertEqual(self.store.task(task_id, self.uid("alice"))["status"], "arretee")
        self.assertEqual(c.call("POST", "/api/tasks/stop", {"id": task_id})[0], 409)

    def test_stop_d_une_tache_en_attente(self):
        task_id, c = self.launch()
        self.internal("POST", "/internal/tasks/question", {"question": "?"}, session=f"arpagona-task-{task_id}")
        self.assertEqual(c.call("POST", "/api/tasks/stop", {"id": task_id})[0], 200)
        self.assertEqual(self.store.task(task_id, self.uid("alice"))["status"], "arretee")

    def test_plafond_de_cout_conserve_sur_la_session_de_la_tache(self):
        task_id, c = self.launch()
        mission = self.store.mission_for_run(self.run_of(task_id))
        self.assertEqual(self.app.mission_session(mission), f"arpagona-task-{task_id}")
        self.app.max_day_usd = 0.001
        self.store.finish_mission(mission["id"], "terminee", "", 1.0)
        status, raw, _ = c.call("POST", "/api/chat", {"text": "encore"})
        self.assertEqual(status, 429)
        status, body = self.internal("POST", "/internal/tasks", {"titre": "T", "condition_fin": "c", "brief": "b"})
        self.assertEqual(status, 429, "le plafond du jour refuse aussi une nouvelle tâche")

    def test_limite_de_huit_taches_ouvertes(self):
        c = self.client("alice")
        c.call("POST", "/api/chat", {"text": "go"})
        for i in range(8):
            self.engines["alice"].next_status = "running"
            self.assertEqual(self.internal("POST", "/internal/tasks", {
                "titre": f"T{i}", "condition_fin": "c", "brief": "b"})[0], 200)
        self.assertEqual(self.internal("POST", "/internal/tasks", {
            "titre": "T9", "condition_fin": "c", "brief": "b"})[0], 429)

    def test_validation_des_champs(self):
        self.client("alice").call("POST", "/api/chat", {"text": "go"})
        for body in ({"titre": "", "condition_fin": "c", "brief": "b"},
                     {"titre": "t", "condition_fin": "", "brief": "b"},
                     {"titre": "t" * 121, "condition_fin": "c", "brief": "b"}):
            self.assertEqual(self.internal("POST", "/internal/tasks", body)[0], 400)

    def test_une_tache_ne_lance_pas_de_tache_et_le_chat_ne_pose_pas_de_question(self):
        task_id, _ = self.launch()
        session = f"arpagona-task-{task_id}"
        self.assertEqual(self.internal("POST", "/internal/tasks", {
            "titre": "t", "condition_fin": "c", "brief": "b"}, session=session)[0], 403)
        self.assertEqual(self.internal("POST", "/internal/tasks/question", {"question": "?"})[0], 403)

    # --- redémarrage ------------------------------------------------------------
    def test_pastilles_identiques_apres_redemarrage(self):
        a, c = self.launch(title="A")
        b, _ = self.launch(title="B")
        self.internal("POST", "/internal/tasks/question", {"question": "?"}, session=f"arpagona-task-{b}")
        self.engines["alice"].status[self.run_of(b)] = "completed"
        wait_for(lambda: self.store.mission_for_run(self.run_of(b))["status"] == "terminee")
        before = self.tasks(c)
        self.server.shutdown()
        self.server.server_close()
        self.store.close()
        self.store = Store(self.db)
        self.start_app()
        self.assertEqual(self.app.resume_watchers(), 1, "seule la tâche en cours est surveillée de nouveau")
        c2 = self.client("alice")
        after = self.tasks(c2)
        self.assertEqual(before, after)
        self.assertEqual((after["en_cours"], after["attendent"]), (1, 1))
        # la tâche en cours finit après le redémarrage : réglée par la surveillance reprise
        self.engines["alice"].status[self.run_of(a)] = "completed"
        self.assertTrue(wait_for(lambda: self.store.task(a, self.uid("alice"))["status"] == "terminee"))

    # --- cloisonnement par compte ----------------------------------------------
    def test_plan_published_by_own_task_session_only(self):
        tid, _ = self.launch()
        session = f"arpagona-task-{tid}"
        plan = {"steps": [{"label": "Source", "done": True}, {"label": "Relire", "done": False}], "next": "Relire"}
        self.assertEqual(self.internal("POST", "/internal/tasks/progress", plan, login="bruno", session=session)[0], 401)
        self.assertEqual(self.internal("POST", "/internal/tasks/progress", plan)[0], 403)
        self.assertEqual(self.internal("POST", "/internal/tasks/progress", {"steps": [{"label": "x", "done": "true"}]}, session=session)[0], 400)
        code, result = self.internal("POST", "/internal/tasks/progress", plan, session=session)
        self.assertEqual(code, 200)
        row = self.store.task(tid, self.uid("alice"))
        assert row is not None
        self.assertEqual(json.loads(row["progress"]), result["progress"])
        self.assertEqual(self.internal("GET", "/internal/tasks", login="bruno")[1]["tasks"], [])

    def test_cloisonnement_inter_comptes(self):
        task_id, alice = self.launch("alice", title="Secrète d'Alice")
        self.internal("POST", "/internal/tasks/question", {"question": "mot de passe ?"},
                      session=f"arpagona-task-{task_id}")
        bruno_task, bruno = self.launch("bruno", title="Tâche de Bruno")
        # 1. liste, fiche, conversation : bruno ne voit rien d'Alice
        listing = self.tasks(bruno)
        self.assertEqual([t["titre"] for t in listing["tasks"]], ["Tâche de Bruno"])
        self.assertEqual((listing["en_cours"], listing["attendent"]), (1, 0))
        self.assertNotIn("Secrète", json.dumps(json.loads(bruno.call("GET", "/api/conversation")[1])))
        self.assertEqual(bruno.call("GET", f"/api/tasks/show?id={task_id}")[0], 404)
        # 2. bruno ne répond pas à la tâche d'Alice
        before = list(self.engines["alice"].sessions)
        self.assertEqual(bruno.call("POST", "/api/tasks/reply", {"id": task_id, "text": "intrus"})[0], 404)
        self.assertEqual(self.engines["alice"].sessions, before)
        self.assertEqual(self.engines["bruno"].sessions.count(f"arpagona-task-{task_id}"), 0)
        # 3. bruno n'arrête pas la tâche d'Alice
        self.assertEqual(bruno.call("POST", "/api/tasks/stop", {"id": task_id})[0], 404)
        self.assertEqual(self.engines["alice"].stopped, [])
        self.assertEqual(self.store.task(task_id, self.uid("alice"))["status"], "attend")
        # 4. canal des outils : le jeton et la session de bruno ne touchent pas la tâche d'Alice
        self.assertEqual(self.internal("POST", "/internal/tasks/reply", {"id": task_id, "reponse": "intrus"},
                                       login="bruno")[0], 404)
        self.assertEqual(self.internal("POST", "/internal/tasks/question", {"question": "faux"}, login="bruno",
                                       session=f"arpagona-task-{task_id}")[0], 401,
                         "session d'Alice avec le jeton de Bruno : refusé")
        self.assertEqual(self.internal("POST", "/internal/tasks/question", {"question": "faux"}, login="alice",
                                       session=f"arpagona-task-{bruno_task}")[0], 401,
                         "session de Bruno avec le jeton d'Alice : refusé")
        liste = self.internal("GET", "/internal/tasks", login="bruno")[1]
        self.assertEqual([t["titre"] for t in liste["tasks"]], ["Tâche de Bruno"])
        # 5. la question d'Alice n'a pas fuité dans les consignes du chat de Bruno
        bruno.call("POST", "/api/chat", {"text": "salut"})
        self.assertNotIn("mot de passe", self.engines["bruno"].instructions[-1] or "")
        # 6. le magasin lui-même filtre : mauvais user_id = rien
        self.assertIsNone(self.store.task(task_id, self.uid("bruno")))
        self.assertFalse(self.store.finish_task(task_id, self.uid("bruno"), "arretee"))
        self.assertFalse(self.store.ask_task(task_id, self.uid("bruno"), "x", "", "bench"))
        self.assertIsNone(self.store.claim_task_reply(task_id, self.uid("bruno"), "legacy"))
        self.assertEqual(self.store.task_missions(task_id, self.uid("bruno")), [])
        self.assertEqual(self.store.tasks(self.uid("bruno"), open_only=True)[0]["title"], "Tâche de Bruno")
        # 7. la tâche d'Alice est intacte et lui répond bien
        self.assertEqual(alice.call("GET", f"/api/tasks/show?id={task_id}")[0], 200)

    def test_admin_non_plus_ne_voit_pas_les_taches_des_autres(self):
        self.store.set_role("bruno", "admin")
        task_id, _ = self.launch("alice")
        bruno = self.client("bruno")
        self.assertEqual(self.tasks(bruno)["tasks"], [])
        self.assertEqual(bruno.call("POST", "/api/tasks/stop", {"id": task_id})[0], 404)

    def test_sans_session_tout_est_refuse(self):
        anon = Client(self.port)
        for method, path, body in (("GET", "/api/tasks", None), ("GET", "/api/tasks/show?id=1", None),
                                   ("POST", "/api/tasks/reply", {"id": 1, "text": "x"}),
                                   ("POST", "/api/tasks/stop", {"id": 1})):
            self.assertEqual(anon.call(method, path, body)[0], 401, path)
        self.assertEqual(self.internal("POST", "/internal/tasks", {}, token="faux")[0], 401)

    def test_requete_sans_marqueur_refusee(self):
        task_id, c = self.launch()
        self.assertEqual(c.call("POST", "/api/tasks/stop", {"id": task_id}, marker=False)[0], 400)

    def test_coupure_arpagona_tasks_0(self):
        self.app.tasks.enabled = False
        self.client("alice").call("POST", "/api/chat", {"text": "go"})
        self.assertEqual(self.internal("POST", "/internal/tasks", {
            "titre": "t", "condition_fin": "c", "brief": "b"})[0], 503)
        self.assertIsNone(self.app.tasks.instructions({"id": self.uid("alice")}))

    def test_migration_base_existante(self):
        import sqlite3
        db = Path(self.tmp.name) / "old.db"
        con = sqlite3.connect(db)
        con.executescript("""CREATE TABLE users (id INTEGER PRIMARY KEY, login TEXT, display_name TEXT, role TEXT,
            pw_salt BLOB, pw_hash BLOB, created_at REAL);
            CREATE TABLE messages (id INTEGER PRIMARY KEY, conversation_id INTEGER, role TEXT, content TEXT,
            status TEXT, run_id TEXT, created_at REAL);
            CREATE TABLE conversations (id INTEGER PRIMARY KEY, user_id INTEGER, hermes_session_id TEXT UNIQUE,
            created_at REAL, closed_at REAL, closed_reason TEXT, parent_id INTEGER);
            CREATE TABLE missions (id INTEGER PRIMARY KEY, user_id INTEGER, conversation_id INTEGER, run_id TEXT,
            title TEXT, status TEXT, created_at REAL, ended_at REAL, cost_usd REAL, result TEXT, stop_reason TEXT);""")
        con.close()
        store = Store(str(db))
        cols = {r["name"] for r in store._all("PRAGMA table_info(messages)")}
        mcols = {r["name"] for r in store._all("PRAGMA table_info(missions)")}
        self.assertIn("task_id", cols)
        self.assertIn("task_id", mcols)
        self.assertEqual(store._all("SELECT * FROM chat_tasks"), [])
        store.close()


if __name__ == "__main__":
    unittest.main()
