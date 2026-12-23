"""Chaîne réelle nginx(auth_request) -> vérificateur -> faux backend, sur ports éphémères en boucle locale.
Ignoré si nginx n'est pas installé avec http_auth_request_module. Utilise le bloc de déploiement réel,
avec uniquement les ports et les noms de fichiers adaptés."""
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import test_cf_access as t
import verify_server
import cf_access

NGINX = shutil.which("nginx") or ("/usr/sbin/nginx" if Path("/usr/sbin/nginx").exists() else None)
CONF = Path(__file__).resolve().parents[3] / "deploy/atlas/cloudflare/access-nginx.conf.example"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def has_auth_request():
    if not NGINX:
        return False
    out = subprocess.run([NGINX, "-V"], capture_output=True, text=True)
    return "http_auth_request_module" in out.stderr + out.stdout


@unittest.skipUnless(has_auth_request(), "nginx avec auth_request absent")
class ChainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = t.key("good", 1)
        ports = {n: free_port() for n in ("verify", "atlas", "gona", "b_atlas", "b_gona")}
        cls.ports = ports
        seen = cls.seen = []

        class Backend(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.server.server_address[1], self.headers.get("X-Auth-User"), self.headers.get("Host"),
                             self.path))
                body = b"backend"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Set-Cookie", "arpagona_session=x; Path=/")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        env = {"CF_ACCESS_TEAM_DOMAIN": t.TEAM, "CF_ACCESS_AUD_ATLAS": t.AUD_ATLAS, "CF_ACCESS_AUD_GONA": t.AUD_GONA,
               "CF_ACCESS_EMAILS_ATLAS": "thibaud@example.test,mael@example.test",
               "CF_ACCESS_EMAILS_GONA": "thibaud@example.test",
               "CF_ACCESS_SERVICE_TOKENS_ATLAS": t.CLIENT_ID}
        verifiers = verify_server.build_verifiers(env, fetcher=lambda team: t.jwks(cls.good))
        for v in verifiers.values():
            v._now = lambda: t.NOW
        cls.servers = []
        for port, handler in ((ports["verify"], verify_server.make_handler(verifiers)),
                              (ports["b_atlas"], Backend), (ports["b_gona"], Backend)):
            srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            cls.servers.append(srv)
        conf = CONF.read_text(encoding="utf-8")
        conf = conf.replace("127.0.0.1:8722", f"127.0.0.1:{ports['verify']}")
        conf = conf.replace("listen 127.0.0.1:8720;", f"listen 127.0.0.1:{ports['atlas']};")
        conf = conf.replace("listen 127.0.0.1:8721;", f"listen 127.0.0.1:{ports['gona']};")
        conf = conf.replace("proxy_pass http://127.0.0.1:8700;", f"proxy_pass http://127.0.0.1:{ports['b_atlas']};")
        # En production, l'amont GONA est en HTTPS vérifié (CA privée) ; le banc de test utilise un amont HTTP simple.
        conf = conf.replace("proxy_pass https://127.0.0.1:18710;", f"proxy_pass http://127.0.0.1:{ports['b_gona']};")
        conf = "\n".join(l for l in conf.splitlines() if not l.strip().startswith(("proxy_ssl_trusted_certificate", "proxy_ssl_verify", "proxy_ssl_name")))
        assert f"127.0.0.1:{ports['b_gona']}" in conf, "amont GONA non substitué"
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        for nom in ("atlas-access-header.conf", "gona-access-header.conf"):  # secrets de prod -> faux en-têtes de banc
            (d / nom).write_text('proxy_set_header X-Banc-Access "banc";\n', encoding="utf-8")
            conf = conf.replace(f"/etc/arpagona-tls/{nom}", str(d / nom))
        (d / "nginx.conf").write_text(
            f"pid {d}/nginx.pid;\nerror_log {d}/err.log;\nevents {{}}\nhttp {{\n access_log off;\n"
            f" client_body_temp_path {d}/b; proxy_temp_path {d}/p; fastcgi_temp_path {d}/f;\n"
            f" uwsgi_temp_path {d}/u; scgi_temp_path {d}/s;\n{conf}\n}}\n", encoding="utf-8")
        check = subprocess.run([NGINX, "-t", "-c", str(d / "nginx.conf")], capture_output=True, text=True)
        assert check.returncode == 0, check.stderr
        cls.proc = subprocess.Popen([NGINX, "-c", str(d / "nginx.conf"), "-g", "daemon off;"],
                                    stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", ports["atlas"]), 0.2).close()
                break
            except OSError:
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(5)
        for s in cls.servers:
            s.shutdown()
            s.server_close()
        cls.tmp.cleanup()

    def get(self, which, tok=None, host=None, path="/api/me"):
        req = urllib.request.Request(f"http://127.0.0.1:{self.ports[which]}{path}")
        if tok:
            req.add_header(cf_access.HEADER, tok)
        if host:
            req.add_header("Host", host)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as err:
            err.close()
            return err.code, b"", err.headers

    def test_sans_jeton_le_backend_nest_jamais_atteint(self):
        before = len(self.seen)
        self.assertEqual(self.get("atlas")[0], 401)
        self.assertEqual(self.get("gona")[0], 401)
        self.assertEqual(self.get("atlas", "a.b.c")[0], 401)
        self.assertEqual(len(self.seen), before)

    def test_jeton_valide_passe_et_cookie_durci(self):
        status, body, headers = self.get("atlas", t.token(self.good))
        self.assertEqual((status, body), (200, b"backend"))
        cookie = headers.get("Set-Cookie", "")
        for flag in ("Secure", "HttpOnly", "SameSite=Strict"):
            self.assertIn(flag, cookie)
        self.assertIn("Strict-Transport-Security", headers)
        self.assertEqual(self.seen[-1][1:3], ("thibaud@example.test", "atlas.arpagona.com"))

    def test_mael_passe_sur_atlas_pas_sur_gona(self):
        mael = {"email": "mael@example.test"}
        self.assertEqual(self.get("atlas", t.token(self.good, mael))[0], 200)
        self.assertEqual(self.get("gona", t.token(self.good, {**mael, "aud": [t.AUD_GONA]}))[0], 401)
        self.assertEqual(self.get("gona", t.token(self.good, {"aud": [t.AUD_GONA]}))[0], 200)

    def test_jeton_atlas_inutilisable_sur_gona_et_inversement(self):
        self.assertEqual(self.get("gona", t.token(self.good))[0], 401)
        self.assertEqual(self.get("atlas", t.token(self.good, {"aud": [t.AUD_GONA]}))[0], 401)

    def test_en_tete_x_auth_user_forge_ecrase(self):
        req = urllib.request.Request(f"http://127.0.0.1:{self.ports['atlas']}/api/me")
        req.add_header(cf_access.HEADER, t.token(self.good))
        req.add_header("X-Auth-User", "pirate@example.test")
        urllib.request.urlopen(req).close()
        self.assertEqual(self.seen[-1][1], "thibaud@example.test")

    BRAS = "/api/modules/ductia/bras/"

    def raw(self, path, tok=None, method="GET", full=False):
        """Requête avec chemin brut (urllib ne normalise pas, mais on évite toute réécriture côté client)."""
        with socket.create_connection(("127.0.0.1", self.ports["atlas"]), 5) as s:
            head = f"{method} {path} HTTP/1.1\r\nHost: atlas.arpagona.com\r\nConnection: close\r\nContent-Length: 0\r\n"
            if tok:
                head += f"{cf_access.HEADER}: {tok}\r\n"
            s.sendall((head + "\r\n").encode())
            data = b""
            while chunk := s.recv(4096):
                data += chunk
        code = int(data.split(b" ", 2)[1])
        if not full:
            return code
        head = data.split(b"\r\n\r\n", 1)[0].decode("latin-1").split("\r\n")[1:]
        return code, {k.strip().lower(): v.strip() for k, _, v in (h.partition(":") for h in head)}

    def cle(self, **extra):
        return t.token(self.good, {**t.SERVICE, **extra})

    def test_cle_passe_sur_bras_seulement(self):
        before = len(self.seen)
        for path in (self.BRAS + "etat", self.BRAS + "ordre?logiciel=solidworks&attente=25", self.BRAS + "fichier/42"):
            self.assertEqual(self.get("atlas", self.cle(), path=path)[0], 200, path)
        self.assertEqual(len(self.seen), before + 3)
        # X-Auth-User vide pour une clé (pas d'e-mail) et secret partagé transmis
        self.assertFalse(self.seen[-1][1])  # nginx n'envoie pas un en-tête vide
        self.assertEqual(self.seen[-1][2], "atlas.arpagona.com")
        # partout ailleurs, la clé est refusée et le backend n'est pas atteint
        before = len(self.seen)
        for path in ("/", "/api/me", "/api/modules/ductia/", "/api/modules/autre/bras/etat",
                     "/api/modules/ductia/brasx/etat", "/api/modules/ductia/bras-autre/etat"):
            self.assertEqual(self.get("atlas", self.cle(), path=path)[0], 401, path)
        self.assertEqual(len(self.seen), before)
        # sans « / » final : nginx répond par une redirection vers le préfixe lui-même, sans atteindre le backend
        code, entetes = self.raw("/api/modules/ductia/bras", self.cle(), full=True)
        self.assertEqual(code, 301)
        # redirection relative : jamais http://…:port_interne (refusée par la CSP de la page derrière Cloudflare)
        self.assertEqual(entetes.get("location"), "/api/modules/ductia/bras/")
        self.assertEqual(len(self.seen), before)

    def test_chemin_brut_hors_prefixe_refuse(self):
        """Sens inverse : chemin brut HORS du préfixe que nginx normalise DANS le préfixe. nginx transmet le chemin
        brut au noyau (proxy_pass sans URI) : il doit être refusé avant le vérificateur, backend jamais atteint."""
        before = len(self.seen)
        for path in ("/api/me/../modules/ductia/bras/etat", "/api/login/%2e%2e/modules/ductia/bras/etat",
                     "/index.html/../api/modules/ductia/bras/etat", "/api/modules/autre/bras/../../ductia/bras/etat",
                     "/x/%2E%2E/api/modules/ductia/bras/etat"):
            self.assertEqual(self.raw(path, self.cle()), 400, path)
        self.assertEqual(len(self.seen), before, "le backend a été atteint par un chemin brut hors du préfixe")

    def test_cle_inconnue_ou_personne_refusee_sur_bras(self):
        before = len(self.seen)
        self.assertEqual(self.get("atlas", self.cle(common_name="inconnue.access"), path=self.BRAS + "etat")[0], 401)
        self.assertEqual(self.get("atlas", t.token(self.good), path=self.BRAS + "etat")[0], 401)
        self.assertEqual(self.get("atlas", self.cle(aud=[t.AUD_GONA]), path=self.BRAS + "etat")[0], 401)
        self.assertEqual(self.get("atlas", path=self.BRAS + "etat")[0], 401)
        self.assertEqual(self.get("atlas", "a.b.c", path=self.BRAS + "etat")[0], 401)
        self.assertEqual(len(self.seen), before)  # sans jeton valide, le backend n'est jamais atteint
        # la clé n'ouvre pas GONA
        self.assertEqual(self.get("gona", self.cle(aud=[t.AUD_GONA]), path=self.BRAS + "etat")[0], 401)

    def test_chemins_pieges_ne_sortent_pas_du_prefixe(self):
        pieges = ("/api/modules/ductia/bras/../../autre", "/api/modules/ductia/bras/%2e%2e/%2e%2e/autre",
                  "/api/modules/ductia/bras/%2E%2E/%2E%2E/autre", "/api/modules/ductia/bras/..%2f..%2fautre",
                  "/api/modules/ductia/bras/../../../me", "/api/modules/ductia/bras/.%2e/.%2e/autre",
                  "/api/modules/ductia/bras//../../autre", "/api/modules/ductia/bras/./../../autre",
                  "/api/modules/ductia/bras%2f..%2f..%2fautre", "/api/modules/ductia/../bras/../../autre")
        before = len(self.seen)
        for path in pieges:
            self.assertEqual(self.raw(path, self.cle()), 401, path)
        self.assertEqual(len(self.seen), before, "le backend a été atteint par un chemin piégé")
        # un chemin qui reste dans le préfixe après normalisation passe, et le backend ne voit jamais /autre
        self.assertEqual(self.raw("/api/modules/ductia/bras/a/../etat", self.cle()), 200)
        self.assertTrue(self.seen[-1][3].startswith(self.BRAS) or self.seen[-1][3].startswith("/api/modules/ductia/bras/"))


if __name__ == "__main__":
    unittest.main()
