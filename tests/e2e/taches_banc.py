"""Banc isolé des tâches de fond (Fil vivant T2, portage Atlas) : VRAI serveur arpagona_api + VRAIS plugins,
moteur Hermès simulé et pilotable. Aucun modèle, aucun secret, données fictives, base jetable.

Usage : python3 tests/e2e/taches_banc.py [port_api=18831] [port_ctl=18832]
Comptes : alice / mot-de-passe-alice-1, bruno / mot-de-passe-bruno-1.
Moteur : un message de chat « lance: <titre> » fait appeler l'outil arpagona_tache_lancer ; les tâches restent
« en cours » jusqu'à une commande de contrôle (POST ctl : {"op": "finish"|"ask"|"restart"|"state", ...}).
"""
import importlib.util
import json
import os
import sys
import tempfile
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "services" / "arpagona-api"))
API_PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 18831
CTL_PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 18832
os.environ["ARPAGONA_API_URL"] = f"http://127.0.0.1:{API_PORT}"

from arpagona_api.agents import AgentProfile, AgentRegistry  # noqa: E402
from arpagona_api.hermes import HermesClient  # noqa: E402
from arpagona_api.server import App, make_handler  # noqa: E402
from arpagona_api.store import Store  # noqa: E402

spec = importlib.util.spec_from_file_location("arpagona_core", RACINE / "plugins/arpagona-core/__init__.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)

USERS = {"alice": "mot-de-passe-alice-1", "bruno": "mot-de-passe-bruno-1"}
TOKENS = {"alice": "outils-alice", "bruno": "outils-bruno"}
TOOL_LOCK = threading.Lock()


class Engine:
    def __init__(self, login):
        self.login, self.runs, self.log = login, {}, []
        engine = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def _send(self, status, payload):
                body = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                if self.path.endswith("/stop"):
                    run = engine.runs.get(self.path.split("/")[3])
                    if run:
                        run["status"], run["output"] = "cancelled", ""
                    return self._send(200, {"status": "stopping"})
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                run_id = f"{login}-{uuid.uuid4().hex[:8]}"
                session, text = data["session_id"], data["input"]
                run = {"status": "running", "output": "", "session": session, "input": text,
                       "tools": [], "instructions": data.get("instructions")}
                engine.runs[run_id] = run
                engine.log.append((session, text, data.get("instructions")))
                if session.startswith("arpagona-task-"):
                    run["tools"] = ["web_search", "read_file"]  # reste « running » jusqu'à la commande
                else:
                    threading.Thread(target=engine.chat_turn, args=(run, session, text), daemon=True).start()
                self._send(202, {"run_id": run_id, "status": "started"})

            def do_GET(self):
                if self.path == "/v1/health":
                    return self._send(200, {"status": "ok"})
                if self.path.startswith("/api/sessions/"):
                    return self._send(404, {})
                run_id = self.path.split("/")[3]
                run = engine.runs.get(run_id)
                if run is None:
                    return self._send(404, {})
                if self.path.endswith("/events"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    for tool in run["tools"]:
                        self.wfile.write(("data: " + json.dumps({"event": "tool.started", "tool": tool}) + "\n\n").encode())
                    if run["session"].startswith("arpagona-task-"):
                        return
                    self.wfile.write(("data: " + json.dumps({"event": "message.delta", "delta": run["output"]}) + "\n\n").encode())
                    return
                self._send(200, {"run_id": run_id, "status": run["status"], "output": run["output"],
                                 "usage": {"cost_usd": 0.0123 if run["status"] != "running" else 0.0}})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def call_tool(self, fn, args, session):
        with TOOL_LOCK:
            os.environ["ARPAGONA_SERVICE_TOKEN"] = TOKENS[self.login]
            return fn(args, session_id=session)

    def chat_turn(self, run, session, text):
        if text.startswith("lance:"):
            title = text.split(":", 1)[1].strip()
            out = self.call_tool(plugin.tache_lancer, {"titre": title, "condition_fin": f"fichier {title} écrit",
                                                       "brief": f"Fais {title}."}, session)
            run["output"] = "C'est lancé : " + title + " " + out[:40]
        elif text.startswith("reponds:"):
            _, tid, rep = text.split(":", 2)
            out = self.call_tool(plugin.tache_repondre, {"id": int(tid), "reponse": rep.strip()}, session)
            run["output"] = "Réponse transmise. " + out[:60]
        else:
            run["output"] = "Réponse finale unique : " + text
        run["status"] = "completed"

    def task_run(self, session):
        for run_id, run in reversed(list(self.runs.items())):
            if run["session"] == session:
                return run
        return None


engines = {login: Engine(login) for login in USERS}
tmp = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
DB = str(Path(tmp.name) / "banc.db")
state = {}


def start_api():
    store = Store(DB)
    for login, pw in USERS.items():
        if store.user_by_login(login) is None:
            store.add_user(login, login.capitalize(), pw)
    app = App(store, HermesClient("http://127.0.0.1:9", "x"), RACINE / "apps/mission-control-web", False,
              watch_interval_s=0.5)
    app.agents = AgentRegistry({l: AgentProfile(l, HermesClient(e.url, "k"), TOKENS[l]) for l, e in engines.items()})
    server = ThreadingHTTPServer(("127.0.0.1", API_PORT), make_handler(app))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app.resume_watchers()
    state.update(store=store, app=app, server=server)


class Ctl(BaseHTTPRequestHandler):
    def log_message(self, *a):
        return

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        op, login = body.get("op"), body.get("login", "alice")
        eng, out = engines[login], {"ok": True}
        session = f"arpagona-task-{body['task']}" if "task" in body else None
        if op == "finish":
            run = eng.task_run(session)
            run["status"], run["output"] = "completed", body.get("output", "Résultat de la tâche.")
        elif op == "progress":
            out = {"tool": eng.call_tool(plugin.tache_progression, body["plan"], session)}
        elif op == "ask":
            r = eng.call_tool(plugin.tache_question, {"question": body["question"], "consequences": body.get("consequences", "")}, session)
            eng.task_run(session)["status"] = "completed"
            out = {"ok": True, "tool": r}
        elif op == "restart":
            state["server"].shutdown(); state["server"].server_close(); state["store"].close()
            start_api()
        elif op == "state":
            out = {"log": [[s, t] for s, t, _ in eng.log]}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


start_api()
print(f"banc prêt : API http://127.0.0.1:{API_PORT} · contrôle http://127.0.0.1:{CTL_PORT}", flush=True)
ThreadingHTTPServer(("127.0.0.1", CTL_PORT), Ctl).serve_forever()
