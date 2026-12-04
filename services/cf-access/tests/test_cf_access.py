"""Tests du contrôle Cloudflare Access. Clés RSA jetables générées à l'exécution (aucun secret dans Git)."""
import base64
import hashlib
import json
import random
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cf_access  # noqa: E402
import verify_server  # noqa: E402

TEAM = "equipe-test.cloudflareaccess.com"
AUD_ATLAS = "a" * 64
AUD_GONA = "b" * 64
CLIENT_ID = "bras-test-0123456789abcdef.access"  # Client ID public d'essai (jamais un secret)
SERVICE = {"email": None, "sub": "", "common_name": CLIENT_ID, "type": "app"}  # forme d'un JWT de clé de service
NOW = 1_800_000_000


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def is_prime(n: int, rng: random.Random) -> bool:
    if n < 4:
        return n in (2, 3)
    if n % 2 == 0:
        return False
    d, r = n - 1, 0
    while d % 2 == 0:
        d, r = d // 2, r + 1
    for _ in range(24):
        x = pow(rng.randrange(2, n - 1), d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def make_key(seed: int, bits: int = 2048):
    rng = random.Random(seed)

    def prime():
        while True:
            c = rng.getrandbits(bits // 2) | (1 << (bits // 2 - 1)) | (1 << (bits // 2 - 2)) | 1
            if is_prime(c, rng) and (c - 1) % 65537:
                return c
    p, q = prime(), prime()
    return p * q, 65537, pow(65537, -1, (p - 1) * (q - 1))


KEYS = {}


def key(name: str, seed: int):
    if name not in KEYS:
        KEYS[name] = make_key(seed)
    return KEYS[name]


def sign(priv, signed: bytes) -> bytes:
    n, _, d = priv
    k = (n.bit_length() + 7) // 8
    digest = cf_access._SHA256_PREFIX + hashlib.sha256(signed).digest()
    em = b"\x00\x01" + b"\xff" * (k - len(digest) - 3) + b"\x00" + digest
    return pow(int.from_bytes(em, "big"), d, n).to_bytes(k, "big")


def jwks(pub, kid="k1"):
    n, e, _ = pub
    return {"keys": [{"kty": "RSA", "kid": kid, "alg": "RS256",
                      "n": b64(n.to_bytes((n.bit_length() + 7) // 8, "big")), "e": b64(e.to_bytes(3, "big"))}]}


def token(priv, claims=None, kid="k1", alg="RS256", header_extra=None):
    base = {"iss": f"https://{TEAM}", "aud": [AUD_ATLAS], "email": "thibaud@example.test",
            "iat": NOW - 10, "nbf": NOW - 10, "exp": NOW + 600, "type": "app"}
    base.update(claims or {})
    base = {k: v for k, v in base.items() if v is not None}  # None = claim absent
    head = {"alg": alg, "kid": kid, "typ": "JWT"}
    head.update(header_extra or {})
    signed = f"{b64(json.dumps(head).encode())}.{b64(json.dumps(base).encode())}"
    return f"{signed}.{b64(sign(priv, signed.encode()))}"


class VerifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = key("good", 1)
        cls.evil = key("evil", 2)

    def verifier(self, aud=AUD_ATLAS, emails=("thibaud@example.test", "mael@example.test"), now=NOW, fetch=None):
        return cf_access.AccessVerifier(TEAM, aud, emails, fetcher=fetch or (lambda team: jwks(self.good)),
                                        now=lambda: now)

    def bras(self, ids=(CLIENT_ID,)):
        return cf_access.AccessVerifier(TEAM, AUD_ATLAS, (), fetcher=lambda team: jwks(self.good),
                                        now=lambda: NOW, service_tokens=ids)

    def test_cle_connue_acceptee_sur_atlas_bras(self):
        claims = self.bras().verify(token(self.good, SERVICE))
        self.assertEqual(claims["common_name"], CLIENT_ID)

    def test_cle_inconnue_refusee_sur_atlas_bras(self):
        for cid in ("autre-cle.access", CLIENT_ID.upper(), CLIENT_ID + "x", ""):
            with self.assertRaises(cf_access.AccessDenied):
                self.bras().verify(token(self.good, {**SERVICE, "common_name": cid}))
        with self.assertRaises(cf_access.AccessDenied):  # claim absent
            self.bras().verify(token(self.good, {**SERVICE, "common_name": None}))

    def test_liste_vide_refuse_tout(self):
        for ids in ((), ("",), (" ", "")):
            with self.assertRaises(cf_access.AccessDenied):
                self.bras(ids).verify(token(self.good, SERVICE))
            with self.assertRaises(cf_access.AccessDenied):  # même un common_name vide
                self.bras(ids).verify(token(self.good, {**SERVICE, "common_name": ""}))

    def test_jeton_de_personne_refuse_sur_atlas_bras(self):
        with self.assertRaises(cf_access.AccessDenied):
            self.bras().verify(token(self.good))
        # personne qui porterait aussi le Client ID : refusée (e-mail présent)
        with self.assertRaises(cf_access.AccessDenied):
            self.bras().verify(token(self.good, {"common_name": CLIENT_ID}))

    def test_cle_refusee_sur_atlas(self):
        with self.assertRaises(cf_access.AccessDenied):
            self.verifier().verify(token(self.good, SERVICE))
        with self.assertRaises(cf_access.AccessDenied):  # même si la liste de comptes est vide
            self.verifier(emails=()).verify(token(self.good, SERVICE))

    def test_atlas_bras_garde_les_controles_du_jeton(self):
        for claims in ({"aud": [AUD_GONA]}, {"exp": NOW - 100}, {"nbf": NOW + 600}, {"iss": "https://autre.cloudflareaccess.com"}):
            with self.assertRaises(cf_access.AccessDenied):
                self.bras().verify(token(self.good, {**SERVICE, **claims}))
        with self.assertRaises(cf_access.AccessDenied):
            self.bras().verify(token(self.evil, SERVICE))  # signature d'une autre clé

    def test_jeton_valide(self):
        claims = self.verifier().verify(token(self.good))
        self.assertEqual(claims["email"], "thibaud@example.test")

    def test_jeton_absent_ou_mal_forme(self):
        v = self.verifier()
        for bad in (None, "", "abc", "a.b", "a.b.c.d", "x" * 9000):
            with self.assertRaises(cf_access.AccessDenied, msg=str(bad)[:10]):
                v.verify(bad)

    def test_mauvais_aud(self):
        with self.assertRaises(cf_access.AccessDenied):
            self.verifier(aud=AUD_GONA).verify(token(self.good))  # jeton Atlas présenté à GONA
        with self.assertRaises(cf_access.AccessDenied):
            self.verifier().verify(token(self.good, {"aud": []}))
        with self.assertRaises(cf_access.AccessDenied):
            self.verifier().verify(token(self.good, {"aud": None}))

    def test_expire(self):
        with self.assertRaises(cf_access.AccessDenied):
            self.verifier().verify(token(self.good, {"exp": NOW - 120}))
        with self.assertRaises(cf_access.AccessDenied):
            self.verifier().verify(token(self.good, {"exp": "jamais"}))
        with self.assertRaises(cf_access.AccessDenied):
            self.verifier().verify(token(self.good, {"exp": None}))

    def test_pas_encore_valide(self):
        with self.assertRaises(cf_access.AccessDenied):
            self.verifier().verify(token(self.good, {"nbf": NOW + 3600}))

    def test_signature_forgee(self):
        with self.assertRaises(cf_access.AccessDenied):
            self.verifier().verify(token(self.evil))  # signé par une autre clé, même kid
        good = token(self.good)
        head, body, sig = good.split(".")
        other = b64(json.dumps({"iss": f"https://{TEAM}", "aud": [AUD_ATLAS], "email": "pirate@example.test",
                                "exp": NOW + 600}).encode())
        with self.assertRaises(cf_access.AccessDenied):
            self.verifier(emails=()).verify(f"{head}.{other}.{sig}")  # charge utile modifiée

    def test_algorithmes_refuses(self):
        v = self.verifier()
        for alg in ("none", "HS256", "RS512"):
            with self.assertRaises(cf_access.AccessDenied, msg=alg):
                v.verify(token(self.good, alg=alg))
        n, _, _ = self.good
        hs = f"{b64(json.dumps({'alg': 'HS256', 'kid': 'k1'}).encode())}.{b64(json.dumps({'aud': [AUD_ATLAS], 'exp': NOW + 9}).encode())}."
        with self.assertRaises(cf_access.AccessDenied):
            v.verify(hs)

    def test_kid_inconnu_et_pas_de_cle(self):
        with self.assertRaises(cf_access.AccessDenied):
            self.verifier().verify(token(self.good, kid="inconnu"))
        def boom(team):
            raise OSError("réseau coupé")
        with self.assertRaises(cf_access.AccessDenied):  # fermé quand les certificats sont injoignables
            self.verifier(fetch=boom).verify(token(self.good))

    def test_mauvais_emetteur(self):
        with self.assertRaises(cf_access.AccessDenied):
            self.verifier().verify(token(self.good, {"iss": "https://autre.cloudflareaccess.com"}))

    def test_compte_non_autorise(self):
        with self.assertRaises(cf_access.AccessDenied):
            self.verifier(emails=("thibaud@example.test",)).verify(token(self.good, {"email": "mael@example.test"}))
        self.verifier(emails=("thibaud@example.test",)).verify(token(self.good, {"email": "Thibaud@Example.test"}))

    def test_rotation_des_cles(self):
        new = key("new", 3)
        state = {"doc": jwks(self.good)}
        clock = {"t": NOW}
        v = cf_access.AccessVerifier(TEAM, AUD_ATLAS, [], fetcher=lambda team: state["doc"], now=lambda: clock["t"])
        v.verify(token(self.good))
        state["doc"] = jwks(new, "k2")
        clock["t"] += 120
        v.verify(token(new, kid="k2", claims={"exp": clock["t"] + 600, "nbf": clock["t"] - 5}))

    def test_module_trop_petit_refuse(self):
        small = make_key(9, 1024)
        v = cf_access.AccessVerifier(TEAM, AUD_ATLAS, [], fetcher=lambda team: jwks(small), now=lambda: NOW)
        with self.assertRaises(cf_access.AccessDenied):
            v.verify(token(small))

    def test_domaine_equipe_impose(self):
        with self.assertRaises(ValueError):
            cf_access.fetch_jwks("evil.example.com")


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = key("good", 1)
        env = {"CF_ACCESS_TEAM_DOMAIN": TEAM, "CF_ACCESS_AUD_ATLAS": AUD_ATLAS, "CF_ACCESS_AUD_GONA": AUD_GONA,
               "CF_ACCESS_EMAILS_ATLAS": "thibaud@example.test,mael@example.test",
               "CF_ACCESS_EMAILS_GONA": "thibaud@example.test",
               "CF_ACCESS_SERVICE_TOKENS_ATLAS": f"autre.access, {CLIENT_ID}"}
        verifiers = verify_server.build_verifiers(env, fetcher=lambda team: jwks(cls.good))
        for v in verifiers.values():
            v._now = lambda: NOW
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), verify_server.make_handler(verifiers))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, path, tok=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}")
        if tok is not None:
            req.add_header(cf_access.HEADER, tok)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.headers.get("X-Auth-User")
        except urllib.error.HTTPError as err:
            err.close()
            return err.code, None

    def test_atlas_valide(self):
        self.assertEqual(self.call("/verify/atlas", token(self.good)), (204, "thibaud@example.test"))
        mael = token(self.good, {"email": "mael@example.test"})
        self.assertEqual(self.call("/verify/atlas", mael)[0], 204)

    def test_absent_refuse(self):
        self.assertEqual(self.call("/verify/atlas")[0], 401)

    def test_mael_refuse_sur_gona(self):
        mael = token(self.good, {"email": "mael@example.test", "aud": [AUD_GONA]})
        self.assertEqual(self.call("/verify/gona", mael)[0], 401)
        self.assertEqual(self.call("/verify/gona", token(self.good, {"aud": [AUD_GONA]}))[0], 204)

    def test_jeton_atlas_refuse_sur_gona(self):
        self.assertEqual(self.call("/verify/gona", token(self.good))[0], 401)

    def test_atlas_bras_http(self):
        self.assertEqual(self.call("/verify/atlas-bras", token(self.good, SERVICE)), (204, None))
        self.assertEqual(self.call("/verify/atlas-bras", token(self.good, {**SERVICE, "common_name": "inconnue.access"}))[0], 401)
        self.assertEqual(self.call("/verify/atlas-bras")[0], 401)
        self.assertEqual(self.call("/verify/atlas-bras", token(self.good))[0], 401)  # personne refusée
        self.assertEqual(self.call("/verify/atlas", token(self.good, SERVICE))[0], 401)  # clé refusée sur atlas
        self.assertEqual(self.call("/verify/gona", token(self.good, {**SERVICE, "aud": [AUD_GONA]}))[0], 401)

    def test_atlas_bras_liste_absente_ou_vide_refuse_tout(self):
        base = {"CF_ACCESS_TEAM_DOMAIN": TEAM, "CF_ACCESS_AUD_ATLAS": AUD_ATLAS}
        for extra in ({}, {"CF_ACCESS_SERVICE_TOKENS_ATLAS": ""}, {"CF_ACCESS_SERVICE_TOKENS_ATLAS": " , "}):
            v = verify_server.build_verifiers({**base, **extra}, fetcher=lambda team: jwks(self.good))
            self.assertIn("atlas-bras", v)
            v["atlas-bras"]._now = lambda: NOW
            with self.assertRaises(cf_access.AccessDenied):
                v["atlas-bras"].verify(token(self.good, SERVICE))
        self.assertNotIn("atlas-bras", verify_server.build_verifiers({"CF_ACCESS_TEAM_DOMAIN": TEAM}))

    def test_route_inconnue_ou_application_non_configuree(self):
        self.assertEqual(self.call("/verify/autre", token(self.good))[0], 403)
        self.assertEqual(self.call("/", token(self.good))[0], 403)
        self.assertEqual(verify_server.build_verifiers({}), {})  # rien de configuré : tout refusé


if __name__ == "__main__":
    unittest.main()
