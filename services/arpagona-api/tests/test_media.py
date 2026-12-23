"""Images du fil (/api/media) : par compte, jamais hors du dossier de l'agent du compte.

Données fictives, deux comptes, deux dossiers d'agent. Un chemin hors racine, un lien symbolique qui sort,
un « .. », un fichier non image ou un compte sans racine : même réponse 404, sans détail.
"""
import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from arpagona_api.agents import AgentProfile, AgentRegistry
from arpagona_api.hermes import HermesClient
from arpagona_api.server import App, make_handler
from arpagona_api.store import Store
from test_api import Client

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082")
PW = {"mael": "mot-de-passe-mael-1", "thibaud": "mot-de-passe-thibaud-1", "sans": "mot-de-passe-sans-1"}


class MediaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        (base / "web").mkdir()
        (base / "web" / "index.html").write_text("<title>x</title>", encoding="utf-8")
        self.dirs = {login: base / f"agent-{login}" for login in ("mael", "thibaud")}
        for login, directory in self.dirs.items():
            (directory / "workspace").mkdir(parents=True)
            (directory / "workspace" / "image.png").write_bytes(PNG)
            (directory / "workspace" / "note.txt").write_text("secret " + login, encoding="utf-8")
        self.outside = base / "partage"
        self.outside.mkdir()
        (self.outside / "commun.png").write_bytes(PNG)
        (self.dirs["mael"] / "workspace" / "evasion.png").symlink_to(self.outside / "commun.png")
        profiles = {login: AgentProfile(login, HermesClient("http://127.0.0.1:9", "cle"), f"outils-{login}", self.dirs[login])
                    for login in ("mael", "thibaud")}
        profiles["sans"] = AgentProfile("sans", HermesClient("http://127.0.0.1:9", "cle"), "outils-sans")
        self.store = Store(str(base / "t.db"))
        for login, password in PW.items():
            self.store.add_user(login, login.capitalize(), password)
        self.app = App(self.store, HermesClient("http://127.0.0.1:9", "cle"), base / "web", False)
        self.app.agents = AgentRegistry(profiles)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.store.close()
        self.tmp.cleanup()

    def get(self, login, path):
        client = Client(self.port)
        if login:
            self.assertEqual(client.login(login, PW[login]), 200)
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"X-Arpagona": "1"}
        if client.cookie:
            headers["Cookie"] = client.cookie
        from urllib.parse import quote
        conn.request("GET", "/api/media?path=" + quote(str(path), safe=""), headers=headers)
        resp = conn.getresponse()
        body = resp.read()
        result = (resp.status, resp.getheader("Content-Type"), resp.getheader("Content-Security-Policy"), body)
        conn.close()
        return result

    def test_le_compte_lit_une_image_de_son_dossier(self):
        status, ctype, csp, body = self.get("thibaud", self.dirs["thibaud"] / "workspace" / "image.png")
        self.assertEqual((status, ctype, body), (200, "image/png", PNG))
        self.assertIn("default-src 'self'", csp)

    def test_cloisonnement_un_compte_ne_lit_pas_le_dossier_d_un_autre(self):
        for login, other in (("mael", "thibaud"), ("thibaud", "mael")):
            self.assertEqual(self.get(login, self.dirs[other] / "workspace" / "image.png")[0], 404, login)

    def test_chemin_hors_du_dossier_du_compte_refuse(self):
        for path in (self.outside / "commun.png", "/etc/passwd", "/etc/hostname.png", self.dirs["thibaud"].parent / "t.db"):
            self.assertEqual(self.get("thibaud", path)[0], 404, str(path))

    def test_lien_symbolique_qui_sort_refuse(self):
        self.assertEqual(self.get("mael", self.dirs["mael"] / "workspace" / "evasion.png")[0], 404)

    def test_chemin_relatif_ou_avec_point_point_refuse(self):
        self.assertEqual(self.get("thibaud", "image.png")[0], 404)
        sneaky = str(self.dirs["thibaud"] / "workspace" / ".." / ".." / "partage" / "commun.png")
        self.assertEqual(self.get("thibaud", sneaky)[0], 404)
        self.assertEqual(self.get("thibaud", "")[0], 404)

    def test_fichier_non_image_refuse(self):
        self.assertEqual(self.get("thibaud", self.dirs["thibaud"] / "workspace" / "note.txt")[0], 404)

    def test_compte_sans_racine_media_ou_sans_session(self):
        self.assertEqual(self.get("sans", self.dirs["thibaud"] / "workspace" / "image.png")[0], 404)
        self.assertEqual(self.get(None, self.dirs["thibaud"] / "workspace" / "image.png")[0], 401)

    def test_registre_charge_media_root_optionnel(self):
        keys = Path(self.tmp.name) / "k"
        keys.write_text("secret\n", encoding="ascii")
        tokens = []
        for n in (1, 2):
            t = Path(self.tmp.name) / f"t{n}"
            t.write_text(f"jeton-{n}\n", encoding="ascii")
            tokens.append(t)
        registry = Path(self.tmp.name) / "agents.json"
        registry.write_text(json.dumps({"agents": {
            "a": {"hermes_url": "http://127.0.0.1:1", "hermes_key_file": str(keys), "service_token_file": str(tokens[0]),
                  "media_root": str(self.dirs["mael"])},
            "b": {"hermes_url": "http://127.0.0.1:2", "hermes_key_file": str(keys), "service_token_file": str(tokens[1])}}}), encoding="utf-8")
        loaded = AgentRegistry.load(registry)
        self.assertEqual(loaded.for_login("a").media_root, self.dirs["mael"])
        self.assertIsNone(loaded.for_login("b").media_root)


if __name__ == "__main__":
    unittest.main()
