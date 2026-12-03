"""Prise à modules (docs/MODULES.md) : lecture du dossier, API /api/modules et fichiers /modules/.

Sans module, rien ne change ; un module cassé est ignoré avec sa raison et ne casse pas le noyau.
"""
import json
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # lançable depuis la racine du dépôt

from arpagona_api import modules as M  # noqa: E402
from arpagona_api.hermes import HermesClient  # noqa: E402
from arpagona_api.server import App, make_handler  # noqa: E402
from arpagona_api.store import Store  # noqa: E402

from test_api import PASSWORD_A, Client  # noqa: E402


def poser(root: Path, mid: str, conf, ecran: str | None = "index.html", contenu: str = "<p>écran</p>") -> Path:
    folder = root / mid
    folder.mkdir(parents=True)
    if conf is not None:
        text = conf if isinstance(conf, str) else json.dumps(conf)
        (folder / "module.json").write_text(text, encoding="utf-8")
    if ecran:
        (folder / ecran).write_text(contenu, encoding="utf-8")
    return folder


class LectureDuDossier(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "modules"
        self.root.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_sans_dossier_ou_dossier_vide_liste_vide(self):
        self.assertEqual(M.load(None), [])
        self.assertEqual(M.load(Path(self.tmp.name) / "absent"), [])
        self.assertEqual(M.load(self.root), [])

    def test_module_valide(self):
        poser(self.root, "bonjour", {"titre": "Bonjour"})
        self.assertEqual(M.load(self.root), [{"id": "bonjour", "statut": "actif", "titre": "Bonjour",
                                              "groupe": "Modules", "ordre": 100,
                                              "ecran": "/modules/bonjour/index.html"}])

    def test_debranche_par_actif_false(self):
        poser(self.root, "bonjour", {"titre": "Bonjour", "actif": False})
        self.assertEqual(M.load(self.root), [])

    def test_ordre_puis_nom(self):
        poser(self.root, "zeta", {"titre": "Z", "ordre": 1})
        poser(self.root, "alpha", {"titre": "A", "ordre": 2})
        poser(self.root, "beta", {"titre": "B", "ordre": 2})
        self.assertEqual([m["id"] for m in M.load(self.root)], ["zeta", "alpha", "beta"])

    def test_modules_casses_ignores_avec_raison(self):
        poser(self.root, "json-casse", "{pas du json")
        poser(self.root, "sans-conf", None)
        poser(self.root, "sans-titre", {"ordre": 1})
        poser(self.root, "sans-ecran", {"titre": "X"}, ecran=None)
        poser(self.root, "kanban", {"titre": "Faux kanban"})
        poser(self.root, "Majuscule", {"titre": "X"})
        poser(self.root, "evasion", {"titre": "X", "ecran": "../../secret.html"})
        poser(self.root, "liste", [1, 2])
        poser(self.root, "bon", {"titre": "Bon"})
        result = M.load(self.root)
        self.assertEqual(result[0]["id"], "bon")
        ignores = {m["id"]: m for m in result[1:]}
        self.assertEqual(set(ignores), {"json-casse", "sans-conf", "sans-titre", "sans-ecran", "kanban",
                                        "Majuscule", "evasion", "liste"})
        for m in ignores.values():
            self.assertEqual(m["statut"], "ignore")
            self.assertTrue(m["raison"])
            self.assertNotIn("ecran", m)

    def test_fichier_jamais_hors_du_module(self):
        folder = poser(self.root, "bonjour", {"titre": "Bonjour"})
        (self.root / "secret.html").write_text("non", encoding="utf-8")
        self.assertIsNone(M.resolve_file(folder, "../secret.html"))
        self.assertIsNone(M.resolve_file(folder, "module.py"))
        self.assertIsNotNone(M.resolve_file(folder, "index.html"))


class ApiModules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        static = base / "web"
        static.mkdir()
        (static / "index.html").write_text("<title>ARPAGONA</title>", encoding="utf-8")
        self.root = base / "modules"
        self.root.mkdir()
        self.store = Store(str(base / "test.db"))
        self.store.add_user("alice", "Alice Fictive", PASSWORD_A)

    def start(self, modules_dir):
        self.app = App(self.store, HermesClient("http://127.0.0.1:9", "cle-de-test"), Path(self.tmp.name) / "web",
                       cookie_secure=False, modules_dir=modules_dir)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        client = Client(self.server.server_address[1])
        self.assertEqual(client.login("alice", PASSWORD_A), 200)
        return client

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_sans_reglage_liste_vide(self):
        client = self.start(None)
        status, raw, _ = client.call("GET", "/api/modules")
        self.assertEqual((status, json.loads(raw)), (200, {"modules": []}))

    def test_non_connecte_refuse(self):
        self.start(self.root)
        anon = Client(self.server.server_address[1])
        self.assertEqual(anon.call("GET", "/api/modules")[0], 401)
        poser(self.root, "bonjour", {"titre": "Bonjour"})
        self.assertEqual(anon.call("GET", "/modules/bonjour/index.html")[0], 401)

    def test_brancher_debrancher_sans_redemarrer(self):
        client = self.start(self.root)
        poser(self.root, "bonjour", {"titre": "Bonjour"}, contenu="<p>Bonjour</p>")
        modules = json.loads(client.call("GET", "/api/modules")[1])["modules"]
        self.assertEqual([m["id"] for m in modules], ["bonjour"])
        status, raw, _ = client.call("GET", "/modules/bonjour/index.html")
        self.assertEqual((status, raw), (200, "<p>Bonjour</p>"))
        (self.root / "bonjour" / "module.json").write_text(json.dumps({"titre": "Bonjour", "actif": False}))
        self.assertEqual(json.loads(client.call("GET", "/api/modules")[1])["modules"], [])
        self.assertEqual(client.call("GET", "/modules/bonjour/index.html")[0], 404)

    def test_module_casse_noyau_debout(self):
        client = self.start(self.root)
        poser(self.root, "casse", "{oups")
        modules = json.loads(client.call("GET", "/api/modules")[1])["modules"]
        self.assertEqual(modules[0]["statut"], "ignore")
        self.assertEqual(client.call("GET", "/modules/casse/index.html")[0], 404)
        self.assertEqual(client.call("GET", "/api/health")[0], 200)
        self.assertEqual(client.call("GET", "/")[0], 200)

    def test_cadre_permis_seulement_pour_un_module(self):
        client = self.start(self.root)
        poser(self.root, "bonjour", {"titre": "Bonjour"})
        import http.client
        for path, attendu in (("/modules/bonjour/index.html", "SAMEORIGIN"), ("/", "DENY")):
            conn = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
            conn.request("GET", path, headers={"Cookie": client.cookie, "X-Arpagona": "1"})
            resp = conn.getresponse()
            resp.read()
            self.assertEqual(resp.getheader("X-Frame-Options"), attendu)
            conn.close()

    def test_pas_de_fichier_hors_module(self):
        client = self.start(self.root)
        poser(self.root, "bonjour", {"titre": "Bonjour"})
        (self.root / "secret.html").write_text("non", encoding="utf-8")
        for path in ("/modules/bonjour/../secret.html", "/modules/bonjour/%2e%2e/secret.html",
                     "/modules/bonjour/module.json", "/modules/absent/index.html", "/modules/bonjour/"):
            status, raw, _ = client.call("GET", path)
            self.assertNotEqual(raw, "non", path)
            self.assertIn(status, (200, 404), path)
            if path.endswith("module.json"):
                self.assertEqual(status, 200)  # le réglage du module est lisible : il ne contient aucun secret


if __name__ == "__main__":
    unittest.main()
