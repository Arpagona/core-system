"""Faux moteur Hindsight (copie de services/arpagona-api/tests/test_memoire.py, Arpagona/core-system) : données fictives."""
import json
import re
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

WORD = re.compile(r"\w+", re.UNICODE)


class FakeHindsight:
    """Faux moteur de mémoire (une instance, plusieurs banques)."""

    def __init__(self):
        self.units: dict[str, dict] = {}          # id -> unité (faits et observations)
        self.docs: dict[tuple[str, str], str] = {}  # (banque, document) -> texte brut
        self.lag = 0          # nombre de rappels pendant lesquels une observation corrigée garde l'ancien texte
        self.sticky = False   # défaut simulé : le moteur ne retire pas les observations d'un fait oublié
        self.recalls = 0
        self.seen: list[tuple[str, str]] = []
        self.lock = threading.Lock()
        engine = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def _go(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}") if n else {}
                with engine.lock:
                    try:
                        status, payload = engine.handle(self.command, self.path, body)
                    except Exception:  # un défaut du faux moteur doit se voir, pas se confondre avec un refus
                        import traceback
                        traceback.print_exc()
                        status, payload = 500, {"detail": "faux moteur en défaut"}
                engine.seen.append((self.command, urlsplit(self.path).path))
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PATCH = do_DELETE = _go

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    # --- données de test -------------------------------------------------------
    def add_doc(self, bank, doc, raw, facts, tags=(), metadata=None):
        """Un document source et ses faits (+ une observation dérivée par fait). Retourne les ids des faits."""
        ids = []
        with self.lock:
            self.docs[(bank, doc)] = raw
            for i, text in enumerate(facts):
                uid = str(uuid.uuid4())
                self.units[uid] = {"id": uid, "bank": bank, "text": text + " | Involving: témoin", "context": "témoin fictif",
                                   "date": f"2026-12-0{i + 1}T10:00:00+00:00", "type": "world", "document_id": doc,
                                   "chunk_id": f"{bank}_{doc}_0", "tags": list(tags), "metadata": dict(metadata or {}),
                                   "state": "valid", "source_memory_ids": []}
                ids.append(uid)
                self._observe(bank, uid, text)
        return ids

    def _observe(self, bank, uid, text, stale_text=None):
        oid = str(uuid.uuid4())
        self.units[oid] = {"id": oid, "bank": bank, "text": text, "context": "", "date": "2026-12-01T10:00:00+00:00",
                           "type": "observation", "document_id": None, "chunk_id": None, "tags": [], "metadata": {},
                           "state": "valid", "source_memory_ids": [uid], "stale_text": stale_text, "stale_recalls": self.lag if stale_text else 0}

    def bank_units(self, bank, **kw):
        return [u for u in self.units.values() if u["bank"] == bank and all(u.get(k) == v for k, v in kw.items())]

    def everything_recalled(self, bank):
        """Tout le texte que le moteur peut rendre pour cette banque : faits valides, observations et extraits bruts."""
        texts = [u["text"] for u in self.bank_units(bank) if u["state"] == "valid"]
        texts += [u.get("stale_text") or "" for u in self.bank_units(bank) if u["state"] == "valid"]
        texts += [raw for (b, _), raw in self.docs.items() if b == bank]
        return "\n".join(texts)

    # --- API Hindsight imitée ----------------------------------------------------
    def handle(self, method, raw_path, body):
        parts = urlsplit(raw_path)
        path, query = parts.path, parse_qs(parts.query)
        m = re.match(r"^/v1/default/banks/([^/]+)(/.*)?$", path)
        if not m:
            return 404, {}
        bank, rest = m.group(1), m.group(2) or ""
        if method == "GET" and rest == "/memories/list":
            items = [u for u in self.bank_units(bank)
                     if (not query.get("state") or u["state"] == query["state"][0])
                     and (not query.get("type") or u["type"] == query["type"][0])
                     and (not query.get("document_id") or u["document_id"] == query["document_id"][0])
                     and (not query.get("q") or query["q"][0].lower() in u["text"].lower())]
            items.sort(key=lambda u: u["date"], reverse=True)
            limit, offset = int(query.get("limit", ["100"])[0]), int(query.get("offset", ["0"])[0])
            out = [{**u, "fact_type": u["type"]} for u in items[offset:offset + limit]]
            return 200, {"items": out, "total": len(items), "limit": limit, "offset": offset}
        m2 = re.match(r"^/memories/([0-9a-f-]{36})$", rest)
        if m2:
            unit = self.units.get(m2.group(1))
            if unit is None or unit["bank"] != bank:
                return 404, {"detail": "not found"}
            if method == "GET":
                return 200, dict(unit)
            if method == "PATCH":
                if "text" in body:
                    if not self.sticky:
                        self._drop_observations(unit["id"])
                    old = unit["text"]
                    unit["text"] = body["text"]
                    if "context" in body:
                        unit["context"] = body["context"]
                    if "entities" in body:
                        unit["entities"] = body["entities"]
                    if body["text"] != "[oublié]":
                        self._observe(bank, unit["id"], body["text"], stale_text=old)
                if body.get("state") == "invalidated":
                    unit["state"] = "invalidated"
                    if not self.sticky:
                        self._drop_observations(unit["id"])
                return 200, dict(unit)
        if method == "GET" and (m3 := re.match(r"^/documents/([^/]+)/chunks$", rest)):
            raw = self.docs.get((bank, m3.group(1)))
            if raw is None:
                return 404, {}
            return 200, {"items": [{"chunk_id": f"{bank}_{m3.group(1)}_0", "chunk_text": raw}], "total": 1}
        if method == "DELETE" and (m4 := re.match(r"^/documents/([^/]+)$", rest)):
            doc = m4.group(1)
            if (bank, doc) not in self.docs:
                return 404, {}
            gone = [u["id"] for u in self.bank_units(bank, document_id=doc)]
            for uid in gone:
                self._drop_observations(uid)
                del self.units[uid]
            del self.docs[(bank, doc)]
            return 200, {"success": True, "memory_units_deleted": len(gone)}
        if method == "POST" and rest == "/memories/recall":
            self.recalls += 1
            q = set(w for w in WORD.findall(body["query"].lower()) if len(w) > 3)
            results, chunks = [], {}
            for u in self.bank_units(bank):
                if u["state"] != "valid":
                    continue
                shown = u["text"]
                if u.get("stale_text") and u["stale_recalls"] > 0:
                    shown = u["stale_text"]
                    u["stale_recalls"] -= 1
                    if u["stale_recalls"] <= 0:
                        u["stale_text"] = None
                if q & set(WORD.findall(shown.lower())):
                    results.append({"id": u["id"], "text": shown, "type": u["type"], "chunk_id": u["chunk_id"]})
                    if (body.get("include") or {}).get("chunks") is not None and u["chunk_id"]:
                        raw = self.docs.get((bank, u["document_id"]))
                        if raw is not None:
                            chunks[u["chunk_id"]] = {"id": u["chunk_id"], "text": raw}
            return 200, {"results": results, "chunks": chunks}
        return 404, {"detail": "route inconnue du faux moteur"}

    def _drop_observations(self, uid):
        for oid in [o["id"] for o in self.units.values() if o["type"] == "observation" and uid in o["source_memory_ids"]]:
            del self.units[oid]
