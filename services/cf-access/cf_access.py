"""Vérification du jeton Cloudflare Access (en-tête Cf-Access-Jwt-Assertion), bibliothèque standard seule.

Défense en profondeur : l'origine refuse toute requête dont le jeton est absent, mal signé (RS256),
expiré, émis par une autre équipe, destiné à une autre application (`aud`) ou à un compte non autorisé.
Échec = fermé : sans clé connue, tout est refusé.

Deux modes d'identité, jamais mélangés :
- personne : claim `email`, liste `allowed_emails` (/verify/atlas, /verify/gona) ;
- clé de service (Service Token) : claim `common_name` = Client ID, liste `service_tokens`
  (/verify/atlas-bras). Une clé n'a pas d'e-mail. Liste vide = tout refusé.
"""
from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
import urllib.request

HEADER = "Cf-Access-Jwt-Assertion"
# Préfixe DER de DigestInfo pour SHA-256 (RFC 8017 §9.2).
_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")
MIN_MODULUS_BITS = 2048
LEEWAY_S = 30


class AccessDenied(Exception):
    """Jeton refusé ; le message ne contient jamais le jeton."""


def _b64(data: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    except (ValueError, TypeError) as exc:
        raise AccessDenied("base64 invalide") from exc


def _rsa_verify_rs256(n: int, e: int, signed: bytes, signature: bytes) -> bool:
    k = (n.bit_length() + 7) // 8
    if len(signature) != k or n.bit_length() < MIN_MODULUS_BITS or e < 3 or e % 2 == 0:
        return False
    s = int.from_bytes(signature, "big")
    if s >= n:
        return False
    em = pow(s, e, n).to_bytes(k, "big")
    digest = _SHA256_PREFIX + hashlib.sha256(signed).digest()
    expected = b"\x00\x01" + b"\xff" * (k - len(digest) - 3) + b"\x00" + digest
    # Comparaison complète, temps constant.
    import hmac
    return hmac.compare_digest(em, expected)


def parse_jwks(doc: dict) -> dict[str, tuple[int, int]]:
    keys: dict[str, tuple[int, int]] = {}
    for key in doc.get("keys", []):
        if key.get("kty") == "RSA" and key.get("kid") and key.get("n") and key.get("e"):
            keys[key["kid"]] = (int.from_bytes(_b64(key["n"]), "big"), int.from_bytes(_b64(key["e"]), "big"))
    return keys


def fetch_jwks(team_domain: str, timeout: float = 5.0) -> dict:
    """Certificats publics de l'équipe Access (lecture seule, sans jeton)."""
    url = f"https://{team_domain}/cdn-cgi/access/certs"
    if not team_domain.endswith(".cloudflareaccess.com"):
        raise ValueError("domaine d'équipe inattendu")
    with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310 (https fixe)
        return json.loads(response.read(1 << 20))


class AccessVerifier:
    """Une instance par application Access : `aud` propre, comptes autorisés propres."""

    def __init__(self, team_domain: str, audience: str, allowed_emails=(), fetcher=fetch_jwks,
                 now=time.time, ttl_s: int = 3600, min_refresh_s: int = 60, service_tokens=None):
        if not team_domain or not audience:
            raise ValueError("domaine d'équipe et audience obligatoires")
        self.team_domain = team_domain
        self.audience = audience
        self.allowed = {e.strip().lower() for e in allowed_emails if e.strip()}
        # None = mode personne. Une liste (même vide) = mode clé de service : seuls ces Client ID passent.
        self.service_tokens = None if service_tokens is None else {c.strip() for c in service_tokens if c.strip()}
        self._fetcher = fetcher
        self._now = now
        self._ttl = ttl_s
        self._min_refresh = min_refresh_s
        self._keys: dict[str, tuple[int, int]] = {}
        self._loaded = 0.0
        self._attempt = 0.0
        self._lock = threading.Lock()

    def _refresh(self, force: bool) -> None:
        with self._lock:
            t = self._now()
            if not force and self._keys and t - self._loaded < self._ttl:
                return
            if t - self._attempt < self._min_refresh and self._keys:
                return  # pas de tempête de requêtes sur un `kid` inconnu forgé
            self._attempt = t
            try:
                keys = parse_jwks(self._fetcher(self.team_domain))
            except Exception:  # réseau, JSON : on garde les clés connues, sinon refus
                return
            if keys:
                self._keys, self._loaded = keys, t

    def verify(self, token: str | None) -> dict:
        """Retourne les claims si valide, sinon lève AccessDenied."""
        if not token or token.count(".") != 2 or len(token) > 8192:
            raise AccessDenied("jeton absent ou mal formé")
        head_b64, body_b64, sig_b64 = token.split(".")
        try:
            header = json.loads(_b64(head_b64))
            claims = json.loads(_b64(body_b64))
        except (ValueError, UnicodeDecodeError) as exc:
            raise AccessDenied("jeton illisible") from exc
        if not isinstance(header, dict) or not isinstance(claims, dict):
            raise AccessDenied("jeton illisible")
        if header.get("alg") != "RS256":  # refuse `none`, HS256 et toute substitution d'algorithme
            raise AccessDenied("algorithme refusé")
        kid = header.get("kid")
        self._refresh(force=False)
        if kid not in self._keys:
            self._refresh(force=True)
        if kid not in self._keys:
            raise AccessDenied("clé inconnue")
        n, e = self._keys[kid]
        if not _rsa_verify_rs256(n, e, f"{head_b64}.{body_b64}".encode("ascii"), _b64(sig_b64)):
            raise AccessDenied("signature invalide")
        t = self._now()
        exp = claims.get("exp")
        if not isinstance(exp, (int, float)) or t > exp + LEEWAY_S:
            raise AccessDenied("jeton expiré")
        nbf = claims.get("nbf")
        if isinstance(nbf, (int, float)) and t < nbf - LEEWAY_S:
            raise AccessDenied("jeton pas encore valide")
        if claims.get("iss") != f"https://{self.team_domain}":
            raise AccessDenied("émetteur inattendu")
        aud = claims.get("aud")
        auds = aud if isinstance(aud, list) else [aud]
        if self.audience not in auds:
            raise AccessDenied("audience inattendue")
        if self.service_tokens is not None:
            client_id = claims.get("common_name")
            if claims.get("email") or not isinstance(client_id, str) or client_id not in self.service_tokens:
                raise AccessDenied("clé de service non autorisée")
            return claims
        if claims.get("common_name") and not claims.get("email"):
            raise AccessDenied("clé de service refusée hors /verify/atlas-bras")
        email = str(claims.get("email", "")).lower()
        if self.allowed and email not in self.allowed:
            raise AccessDenied("compte non autorisé")
        return claims
