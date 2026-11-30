"""Identité Cloudflare Access : plus de mot de passe applicatif derrière atlas.arpagona.com.

nginx vérifie le JWT Access puis transmet X-Auth-User et un secret partagé. L'API ne fait
confiance à X-Auth-User qu'avec ce secret exact, et seulement pour les adresses listées.
"""
import http.client
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from arpagona_api.hermes import HermesClient
from arpagona_api.server import App, make_handler
from arpagona_api.store import Store

SECRET = "secret-partage-de-test-0123456789"


class AccessIdentityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        static = Path(self.tmp.name) / "web"
        static.mkdir()
        (static / "index.html").write_text("x", encoding="utf-8")
        self.store = Store(str(Path(self.tmp.name) / "t.db"))
        self.store.add_user("thibaud", "Thibaud", "mot-de-passe-thibaud")
        self.store.add_user("mael", "Maël", "mot-de-passe-mael-ok")
        self.app = App(self.store, HermesClient("http://127.0.0.1:1", "k"), static, cookie_secure=False)
        self.app.access_secret = SECRET
        self.app.access_logins = {"thibaud@example.test": "thibaud", "mael@example.test": "mael"}
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.store.close()
        self.tmp.cleanup()

    def _me(self, headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        conn.request("GET", "/api/me", headers=headers)
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        return resp.status, (json.loads(body) if resp.status == 200 else None)

    def test_access_identity_opens_matching_account(self):
        status, me = self._me({"X-Arpagona-Access": SECRET, "X-Auth-User": "Thibaud@Example.test"})
        self.assertEqual(status, 200)
        self.assertEqual(me["login"], "thibaud")
        status, me = self._me({"X-Arpagona-Access": SECRET, "X-Auth-User": "mael@example.test"})
        self.assertEqual((status, me["login"]), (200, "mael"))

    def test_without_or_with_wrong_secret_is_refused(self):
        self.assertEqual(self._me({"X-Auth-User": "thibaud@example.test"})[0], 401)
        self.assertEqual(self._me({"X-Arpagona-Access": "faux", "X-Auth-User": "thibaud@example.test"})[0], 401)

    def test_unknown_or_missing_address_is_refused(self):
        self.assertEqual(self._me({"X-Arpagona-Access": SECRET, "X-Auth-User": "inconnu@example.test"})[0], 401)
        self.assertEqual(self._me({"X-Arpagona-Access": SECRET})[0], 401)

    def test_disabled_without_configured_secret(self):
        self.app.access_secret = ""
        self.assertEqual(self._me({"X-Arpagona-Access": "", "X-Auth-User": "thibaud@example.test"})[0], 401)


if __name__ == "__main__":
    unittest.main()
