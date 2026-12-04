"""Point de contrôle pour `auth_request` de nginx : 204 si le jeton Access est valide, sinon 401/403.

Écoute 127.0.0.1 seulement. Une route par application : /verify/atlas, /verify/gona.
Configuration par variables d'environnement (aucun secret : l'audience et le domaine d'équipe sont publics) :
  CF_ACCESS_TEAM_DOMAIN   ex. arpagona.cloudflareaccess.com
  CF_ACCESS_AUD_ATLAS     identifiant d'audience de l'application Atlas
  CF_ACCESS_AUD_GONA      identifiant d'audience de l'application GONA
  CF_ACCESS_EMAILS_ATLAS  comptes autorisés, séparés par des virgules (Thibaud, Maël)
  CF_ACCESS_EMAILS_GONA   comptes autorisés (Thibaud seul)
  CF_ACCESS_SERVICE_TOKENS_ATLAS  Client ID (jamais le secret) des clés de service admises sur
                          /verify/atlas-bras, séparés par des virgules. Absente ou vide = tout refusé.
/verify/atlas-bras : même équipe et même audience qu'Atlas, mêmes contrôles de jeton, mais n'accepte que
une clé de service listée (claim common_name). /verify/atlas refuse toujours les clés de service.
Une application sans audience configurée refuse tout (fermé par défaut).
"""
from __future__ import annotations

import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cf_access import HEADER, AccessDenied, AccessVerifier


def build_verifiers(env=os.environ, fetcher=None) -> dict[str, AccessVerifier]:
    team = env.get("CF_ACCESS_TEAM_DOMAIN", "")
    out = {}
    for app in ("atlas", "gona"):
        aud = env.get(f"CF_ACCESS_AUD_{app.upper()}", "")
        if team and aud:
            kwargs = {"fetcher": fetcher} if fetcher else {}
            out[app] = AccessVerifier(team, aud, env.get(f"CF_ACCESS_EMAILS_{app.upper()}", "").split(","), **kwargs)
            if app == "atlas":
                tokens = env.get("CF_ACCESS_SERVICE_TOKENS_ATLAS", "").split(",")
                out["atlas-bras"] = AccessVerifier(team, aud, (), service_tokens=tokens, **kwargs)
    return out


def make_handler(verifiers: dict[str, AccessVerifier]):
    class Handler(BaseHTTPRequestHandler):
        server_version = "cf-verify"
        sys_version = ""

        def log_message(self, fmt, *args):
            return

        def _reply(self, status: int, user: str = "") -> None:
            self.send_response(status)
            self.send_header("Content-Length", "0")
            if user:
                self.send_header("X-Auth-User", user)
            self.send_header("Connection", "close")
            self.end_headers()

        def do_GET(self):
            app = self.path.split("?", 1)[0].removeprefix("/verify/")
            verifier = verifiers.get(app) if self.path.startswith("/verify/") else None
            if verifier is None:
                return self._reply(403)
            try:
                claims = verifier.verify(self.headers.get(HEADER))
            except AccessDenied:
                return self._reply(401)
            self._reply(204, str(claims.get("email", "")).replace("\r", "").replace("\n", ""))

    return Handler


def main() -> None:
    port = int(os.environ.get("CF_ACCESS_VERIFY_PORT", "8722"))
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(build_verifiers()))
    server.serve_forever()


if __name__ == "__main__":
    main()
