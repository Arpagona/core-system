"""Client Finom MCP en LECTURE SEULE pour Mission Control.

- Liste blanche stricte : tout autre outil est refusé avant l'appel réseau.
- Jeton : fichier Hermes (mcp-tokens/finom.json). Refresh automatique via refresh_token
  (client public DCR, PKCE non requis au refresh). Écriture atomique, mode 0600, même format que Hermes.
- Ne journalise ni n'expose jamais un jeton.
"""
import json
import os
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

URL = "https://app.finom.co/mcp"
READ_ONLY = frozenset({
    "transactions__listWallets", "transactions__listTransactions",
    "transactions__getTransactionDetails", "transactions__sumTransactions",
    "invoicing__search_invoices", "invoicing__get_invoice_details",
})
UA = "curl/8.5.0"
_LOCK = threading.Lock()


class FinomError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code  # 'no_token' | 'expired' | 'denied' | 'network' | 'server'
        self.message = message


def _paths():
    d = os.path.join(os.environ.get("FINOM_HERMES_HOME") or os.path.expanduser("~/.hermes/profiles/gpt5"), "mcp-tokens")
    return os.path.join(d, "finom.json"), os.path.join(d, "finom.client.json"), os.path.join(d, "finom.meta.json")


def _load(p):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _save_atomic(p, data):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), prefix=".finom.")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, p)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def refresh(force=False, now=None):
    """Renvoie un jeton d'accès valide (refresh si < 120 s de validité ou force)."""
    now = now or time.time()
    tp, cp, mp = _paths()
    with _LOCK:
        tok = _load(tp)
        if not tok or not tok.get("access_token"):
            raise FinomError("no_token", "Finom non connecté (hermes mcp login finom).")
        if not force and (tok.get("expires_at") or 0) - now > 120:
            return tok["access_token"]
        rt = tok.get("refresh_token")
        cl = _load(cp) or {}
        meta = _load(mp) or {}
        endpoint = meta.get("token_endpoint") or "https://app.finom.co/pa/v1/oauth/token"
        if not rt or not cl.get("client_id"):
            raise FinomError("expired", "Jeton Finom expiré, sans renouvellement possible : relancer hermes mcp login finom.")
        form = {"grant_type": "refresh_token", "refresh_token": rt, "client_id": cl["client_id"]}
        if cl.get("client_secret"):
            form["client_secret"] = cl["client_secret"]
        req = urllib.request.Request(endpoint, urllib.parse.urlencode(form).encode(),
                                     {"content-type": "application/x-www-form-urlencoded", "accept": "application/json", "user-agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                new = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (400, 401):
                raise FinomError("expired", "Jeton Finom expiré ou révoqué : relancer hermes mcp login finom.")
            raise FinomError("server", "Finom : erreur %s au renouvellement." % e.code)
        except (urllib.error.URLError, OSError, ValueError):
            raise FinomError("network", "Finom injoignable.")
        if not new.get("access_token"):
            raise FinomError("expired", "Réponse de renouvellement Finom invalide.")
        out = dict(tok)
        out.update(new)
        out.setdefault("refresh_token", rt)
        out["expires_at"] = now + float(new.get("expires_in") or 3600)
        _save_atomic(tp, out)
        return out["access_token"]


def _post(body, tok, sid=None):
    h = {"user-agent": UA, "content-type": "application/json", "accept": "application/json, text/event-stream",
         "authorization": "Bearer " + tok}
    if sid:
        h["mcp-session-id"] = sid
    req = urllib.request.Request(URL, json.dumps(body).encode(), h)
    try:
        with urllib.request.urlopen(req, timeout=30) as x:
            return x.status, x.headers, x.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode()
    except (urllib.error.URLError, OSError):
        raise FinomError("network", "Finom injoignable.")


def _parse(txt):
    for line in txt.splitlines():
        if line.startswith("data:"):
            txt = line[5:].strip()
            break
    return json.loads(txt)


def call(tool, arguments=None):
    """Appel d'un outil de LECTURE. Renvoie le contenu structuré (ou JSON du texte)."""
    if tool not in READ_ONLY:
        raise FinomError("denied", "Outil Finom non autorisé (lecture seule) : %s" % tool)
    tok = refresh()
    for attempt in (0, 1):
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "gona-mc", "version": "1"}}}
        s, h, b = _post(init, tok)
        if s == 401 and attempt == 0:
            tok = refresh(force=True)
            continue
        if s == 401:
            raise FinomError("expired", "Jeton Finom refusé : relancer hermes mcp login finom.")
        if s != 200:
            raise FinomError("server", "Finom : HTTP %s." % s)
        sid = h.get("mcp-session-id")
        _post({"jsonrpc": "2.0", "method": "notifications/initialized"}, tok, sid)
        s, _, b = _post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                         "params": {"name": tool, "arguments": arguments or {}}}, tok, sid)
        if s != 200:
            raise FinomError("server", "Finom : HTTP %s." % s)
        try:
            res = _parse(b)
        except ValueError:
            raise FinomError("server", "Réponse Finom illisible.")
        if "error" in res:
            raise FinomError("server", "Finom : %s" % str(res["error"].get("message"))[:120])
        r = res.get("result") or {}
        if r.get("isError"):
            raise FinomError("server", "Finom : outil en erreur.")
        if r.get("structuredContent") is not None:
            return r["structuredContent"]
        for c in r.get("content") or []:
            if c.get("type") == "text":
                try:
                    return json.loads(c["text"])
                except ValueError:
                    return {"text": c["text"]}
        return {}
    raise FinomError("expired", "Jeton Finom refusé.")
