"""Client minimal du serveur API d'Hermès Agent (routes /v1/runs), en boucle locale."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Iterator

TERMINAL = {"completed", "failed", "cancelled"}


class HermesError(Exception):
    def __init__(self, message: str = "", status: int | None = None):
        super().__init__(message)
        self.status = status


class HermesClient:
    def __init__(self, base_url: str, api_key: str, timeout_s: float = 30.0, stream_timeout_s: float = 600.0):
        self._base = base_url.rstrip("/")
        self._key = api_key
        self._timeout = timeout_s
        self._stream_timeout = stream_timeout_s

    def _request(self, method: str, path: str, body: dict | None = None, headers: dict | None = None,
                 timeout: float | None = None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self._base + path, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self._key}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        for name, value in (headers or {}).items():
            req.add_header(name, value)
        try:
            return urllib.request.urlopen(req, timeout=timeout or self._timeout)
        except urllib.error.HTTPError as exc:
            raise HermesError(f"moteur : HTTP {exc.code}", exc.code) from exc
        except (urllib.error.URLError, OSError) as exc:
            raise HermesError("moteur injoignable") from exc

    def start_run(self, text: str, session_id: str, idempotency_key: str, instructions: str | None = None) -> str:
        body = {"input": text, "session_id": session_id}
        if instructions:
            body["instructions"] = instructions
        with self._request("POST", "/v1/runs", body, {"Idempotency-Key": idempotency_key}) as resp:
            return json.loads(resp.read())["run_id"]

    def healthy(self) -> bool:
        """Le moteur répond-il ? (contrôle court, pour /status)"""
        try:
            with self._request("GET", "/v1/health", timeout=5) as resp:
                return 200 <= resp.status < 300
        except Exception:
            return False

    def run_status(self, run_id: str) -> dict:
        with self._request("GET", f"/v1/runs/{run_id}") as resp:
            return json.loads(resp.read())

    def session_counters(self, session_id: str) -> dict | None:
        """Compteurs de jetons de la session, mis à jour par le moteur à chaque appel au modèle.

        ``{"input": n, "output": n}`` ; session inconnue du moteur (404) = zéros ;
        ``None`` si le moteur ne répond pas ou renvoie une forme inattendue.
        """
        try:
            with self._request("GET", f"/api/sessions/{session_id}") as resp:
                data = json.loads(resp.read())
        except HermesError as exc:
            return {"input": 0, "output": 0} if exc.status == 404 else None
        except (ValueError, OSError):
            return None
        session = data.get("session") if isinstance(data, dict) else None
        if not isinstance(session, dict):
            return None
        out = {}
        for key, field in (("input", "input_tokens"), ("output", "output_tokens")):
            value = session.get(field, 0)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
                return None
            out[key] = int(value)
        return out

    def steer(self, run_id: str, text: str) -> bool:
        """Injecte un message dans l'exécution en cours. Vrai seulement si le moteur l'accepte ;
        tout refus ou toute panne renvoie faux (l'appelant met alors le message en file)."""
        try:
            with self._request("POST", f"/v1/runs/{run_id}/steer", {"input": text}) as resp:
                if not 200 <= resp.status < 300:
                    return False
                try:
                    return bool(json.loads(resp.read()).get("accepted"))
                except (ValueError, AttributeError):
                    return False
        except HermesError:
            return False

    def stop(self, run_id: str) -> bool:
        """Demande l'arrêt d'une exécution. Vrai si le moteur a accepté la demande."""
        try:
            with self._request("POST", f"/v1/runs/{run_id}/stop", {}) as resp:
                return 200 <= resp.status < 300
        except HermesError:
            return False

    def events(self, run_id: str) -> Iterator[dict]:
        """Événements SSE d'une exécution, jusqu'à la fermeture du flux par le moteur."""
        try:
            with self._request("GET", f"/v1/runs/{run_id}/events", timeout=self._stream_timeout) as resp:
                for raw in resp:
                    line = raw.decode("utf-8", "replace").rstrip("\r\n")
                    if line.startswith("data:"):
                        try:
                            yield json.loads(line[5:].strip())
                        except json.JSONDecodeError:
                            continue
        except OSError as exc:
            raise HermesError("flux du moteur interrompu") from exc
