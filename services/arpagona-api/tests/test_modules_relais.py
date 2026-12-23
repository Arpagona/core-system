"""Relais /api/modules/<id>/… vers le service local d'un module (proposition du 04/12/2026, docs/MODULES.md).

Sans « service » dans module.json, rien ne change. L'identité vient de la session, jamais du navigateur.
Les préfixes « public » passent sans session (le service vérifie son propre jeton).
"""
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arpagona_api import modules as M  # noqa: E402
from arpagona_api.hermes import HermesClient  # noqa: E402
from arpagona_api.server import App, make_handler  # noqa: E402
from arpagona_api.store import Store  # noqa: E402

from test_api import PASSWORD_A, Client  # noqa: E402
from test_modules import poser  # noqa: E402


class FauxService(BaseHTTPRequestHandler):
    vus = []

    def _rep(self):
        n = int(self.headers.get("Content-Length", "0") or 0)
        corps = self.rfile.read(n).decode("utf-8") if n else ""
        FauxService.vus.append({"methode": self.command, "chemin": self.path, "corps": corps,
                                "login": self.headers.get("X-Arpagona-Login"),
                                "cle": self.headers.get("X-Arpagona-Module-Key"),
                                "bras": self.headers.get("X-Ductia-Bras")})
        data = json.dumps({"ok": True, "chemin": self.path}).encode()
        self.send_response(200 if not self.path.startswith("/erreur") else 409)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Empreinte", "abc123")
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = _rep

    def log_message(self, *a):
        pass


class Relais(unittest.TestCase):
    def setUp(self):
        FauxService.vus = []
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        (base / "web").mkdir()
        (base / "web" / "index.html").write_text("<title>ARPAGONA</title>", encoding="utf-8")
        self.root = base / "modules"
        self.root.mkdir()
        self.store = Store(str(base / "test.db"))
        self.store.add_user("alice", "Alice Fictive", PASSWORD_A)
        self.svc = ThreadingHTTPServer(("127.0.0.1", 0), FauxService)
        threading.Thread(target=self.svc.serve_forever, daemon=True).start()
        self.addCleanup(self.svc.server_close)
        self.addCleanup(self.svc.shutdown)
        self.url = f"http://127.0.0.1:{self.svc.server_address[1]}"
        self.app = App(self.store, HermesClient("http://127.0.0.1:9", "cle-de-test"), base / "web",
                       cookie_secure=False, modules_dir=self.root)
        self.app.module_key = "cle-module-essai"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.client = Client(self.server.server_address[1])
        self.assertEqual(self.client.login("alice", PASSWORD_A), 200)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_sans_service_inconnu(self):
        poser(self.root, "bonjour", {"titre": "Bonjour"})
        self.assertEqual(self.client.call("GET", "/api/modules/bonjour/etat")[0], 404)

    def test_get_relaye_avec_identite_de_la_session(self):
        poser(self.root, "ductia", {"titre": "Ductia", "service": self.url})
        status, raw, _ = self.client.call("GET", "/api/modules/ductia/etat?x=1")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["chemin"], "/etat?x=1")
        vu = FauxService.vus[-1]
        self.assertEqual((vu["login"], vu["cle"]), ("alice", "cle-module-essai"))

    def test_post_exige_x_arpagona_et_ecrit_au_journal(self):
        poser(self.root, "ductia", {"titre": "Ductia", "service": self.url})
        status, _, _ = self.client.call("POST", "/api/modules/ductia/taches", {"titre": "essai"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(FauxService.vus[-1]["corps"]), {"titre": "essai"})
        actions = [r["action"] for r in self.store.audit_rows()]
        self.assertIn("module:ductia", actions)

    def test_non_connecte_refuse_sauf_public(self):
        poser(self.root, "ductia", {"titre": "Ductia", "service": self.url, "public": ["bras/"]})
        anon = Client(self.server.server_address[1])
        self.assertEqual(anon.call("GET", "/api/modules/ductia/etat")[0], 401)
        status, raw, _ = anon.call("GET", "/api/modules/ductia/bras/ordres")
        self.assertEqual(status, 200)
        self.assertIsNone(FauxService.vus[-1]["login"])  # aucune identité inventée pour un appel public
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
        c.request("GET", "/api/modules/ductia/bras/fichier/1")
        self.assertEqual(c.getresponse().getheader("X-Empreinte"), "abc123")  # l'empreinte d'un fichier passe le relais

    def test_service_hors_boucle_locale_refuse(self):
        poser(self.root, "ductia", {"titre": "Ductia", "service": "http://exemple.com:80"})
        self.assertEqual(self.client.call("GET", "/api/modules/ductia/etat")[0], 404)

    def test_chemin_qui_remonte_refuse(self):
        poser(self.root, "ductia", {"titre": "Ductia", "service": self.url})
        self.assertEqual(self.client.call("GET", "/api/modules/ductia/../secret")[0], 404)

    def test_service_arrete_503(self):
        poser(self.root, "ductia", {"titre": "Ductia", "service": "http://127.0.0.1:9"})
        self.assertEqual(self.client.call("GET", "/api/modules/ductia/etat")[0], 503)

    def test_erreur_du_service_rendue_telle_quelle(self):
        poser(self.root, "ductia", {"titre": "Ductia", "service": self.url})
        self.assertEqual(self.client.call("GET", "/api/modules/ductia/erreur")[0], 409)

    def test_module_debranche_plus_relaye(self):
        poser(self.root, "ductia", {"titre": "Ductia", "service": self.url, "actif": False})
        self.assertEqual(self.client.call("GET", "/api/modules/ductia/etat")[0], 404)

    def test_service_of(self):
        poser(self.root, "ductia", {"titre": "Ductia", "service": self.url + "/", "public": ["bras/", "../x/"]})
        s = M.service_of(self.root, "ductia")
        self.assertEqual((s["url"], s["public"]), (self.url, []))


if __name__ == "__main__":
    unittest.main()
