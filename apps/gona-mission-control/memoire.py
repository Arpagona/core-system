"""GONA personnelle — copie adaptée de services/arpagona-api/arpagona_api/memoire.py (Arpagona/core-system).
Différences : pas de banque d'équipe (une installation personnelle), clé du moteur lue dans un fichier, et la
« console » est bornée ICI (liste blanche de chemins + corps de correction) puisqu'il n'y a pas de portier devant
le moteur. Le reste (droits, empreinte, confirmation, preuve relue dans le moteur) est identique.

« Ce que l'agent retient » : consulter, corriger et oublier un souvenir (Hindsight, via la console du portier).

Deux zones, comme l'ADR 0008 et le modèle à deux zones :
  - PERSONNELLE : la banque du compte connecté. Lui seul la voit, la corrige, l'oublie. Un administrateur
    n'y a PAS accès (refus croisé, même pour l'admin).
  - ÉQUIPE : la banque commune de l'instance. Tout membre la lit. Corriger ou oublier un fait d'équipe revient
    à son auteur (balise ``auteur:<compte>`` imposée par le portier) ou à un administrateur.

Le navigateur n'envoie JAMAIS un nom de banque : la zone « perso » est toujours celle du compte connecté.
Toutes les écritures passent par la console du portier (jeton propre, opérations bornées) : l'API ne tient pas
la clé amont de Hindsight.

« Oublier » ne masque pas à l'écran, il agit sur le moteur :
  1. le texte du fait est écrasé (``[oublié]``), puis le fait est invalidé (retiré du rappel, des liens et des
     observations qui en dérivent) ;
  2. le document source est supprimé s'il ne porte aucun autre souvenir, ou si l'utilisateur l'a demandé
     (cascade : faits, liens, extraits) ;
  3. la preuve est relue dans le moteur : le rappel, les observations dérivées et l'extrait brut sont interrogés.
« Corriger » remplace le texte du fait sur place (le moteur ré-indexe et ré-consolide ses observations) puis relit
le rappel. Le texte brut de l'échange d'origine n'est pas réécrit : l'API le signale (``source_brute``).

Aucun contenu de souvenir n'entre dans le journal d'audit : seulement la zone, un identifiant court et l'issue.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

TOMBSTONE = "[oublié]"
MAX_FACTS = 400
PAGE = 100
MAX_TEXT = 2000
VERIFY_SECONDS = 40
SOURCE_LABEL_RE = re.compile(r"^(agent|équipe|equipe|humain|import|manuel|recette|mission)[:\w .+-]{0,50}$", re.IGNORECASE)
# Mêmes garde-fous que le portier pour tout texte d'équipe (un secret ou un courrier entier ne s'y verse pas).
MAIL_HEADER_RE = re.compile(r"(?im)^(from|to|cc|subject|message-id|date|received|return-path):")
SECRET_RE = re.compile(r"(?i)(api[_ -]?key|secret|passw|mot de passe|\btoken\b|bearer\s+\S|-----BEGIN|\bsk-[a-z0-9]{8,})")
WORD_RE = re.compile(r"[\w'-]+", re.UNICODE)


class MemoireError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


@dataclass(frozen=True)
class MemoireConfig:
    console_url: str
    console_token: str
    team_bank: str                             # vide sur GONA : pas de zone équipe
    banks: dict[str, str]                      # identité de session -> banque (plusieurs identités peuvent désigner la même)
    verify_seconds: float = VERIFY_SECONDS
    poll_seconds: float = 2.0

    @classmethod
    def load(cls, path: str | Path) -> "MemoireConfig":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        token = Path(raw["key_file"]).read_text(encoding="ascii").strip()
        if not token:
            raise ValueError("clé du moteur vide")
        banks = {str(k): str(v) for k, v in raw["banks"].items()}
        if not banks or any(not BANK_RE.fullmatch(b) for b in banks.values()):
            raise ValueError("banques invalides")
        return cls(raw["url"].rstrip("/"), token, "", banks, float(raw.get("verify_seconds", VERIFY_SECONDS)))


BANK_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
ID_RE = r"[A-Za-z0-9][A-Za-z0-9._:-]{0,199}"
ROUTES = (   # mêmes opérations que la console du portier d'Atlas : lire, corriger, invalider, rappeler, supprimer un document
    ("GET", re.compile(r"^/v1/default/banks/(?P<bank>[^/]+)/memories/list$")),
    ("GET", re.compile(rf"^/v1/default/banks/(?P<bank>[^/]+)/memories/(?!(?:list|recall)$){ID_RE}$")),
    ("PATCH", re.compile(rf"^/v1/default/banks/(?P<bank>[^/]+)/memories/(?!(?:list|recall)$){ID_RE}$")),
    ("POST", re.compile(r"^/v1/default/banks/(?P<bank>[^/]+)/memories/recall$")),
    ("GET", re.compile(rf"^/v1/default/banks/(?P<bank>[^/]+)/documents/{ID_RE}$")),
    ("GET", re.compile(rf"^/v1/default/banks/(?P<bank>[^/]+)/documents/{ID_RE}/chunks$")),
    ("DELETE", re.compile(rf"^/v1/default/banks/(?P<bank>[^/]+)/documents/{ID_RE}$")),
)
CURATE_KEYS = {"text", "context", "entities", "resolve_entities", "state", "reason"}


def allowed(method: str, raw_path: str, body: dict | None, banks: set[str]) -> bool:
    path = urllib.parse.urlsplit(raw_path).path
    if "%" in path or "\\" in path or "//" in path or ".." in path.split("/") or "\x00" in path:
        return False
    if not any(v == method and (m := p.match(path)) and m.group("bank") in banks for v, p in ROUTES):
        return False
    if method == "PATCH":
        if not isinstance(body, dict) or not body or set(body) - CURATE_KEYS or body.get("state") not in (None, "invalidated"):
            return False
    return True


class Console:
    """Client HTTP de la console du portier (boucle locale, jeton propre)."""

    def __init__(self, url: str, token: str, banks: set[str] | None = None, timeout: float = 120):
        self.url, self.token, self.timeout = url.rstrip("/"), token, timeout
        self.banks = set(banks or ())

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        if not allowed(method, path, body, self.banks):
            raise MemoireError(403, "opération hors du périmètre de la vue mémoire")
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, method=method,
                                     headers={"Authorization": f"Bearer {self.token}",
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
                return resp.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                return exc.code, json.loads(raw)
            except ValueError:
                return exc.code, {}
        except (OSError, ValueError) as exc:
            raise MemoireError(503, "moteur de mémoire injoignable") from exc


def clean_text(text: str) -> str:
    """Le fait tel qu'on le lit : Hindsight ajoute « | Involving: … » après le texte, on ne l'affiche pas."""
    return (text or "").split(" | ", 1)[0].strip()


def fingerprint(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", clean_text(text).lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(WORD_RE.findall(text))


def tokens(text: str) -> set[str]:
    return {t for t in normalize(text).split() if len(t) >= 3 or any(c.isdigit() for c in t)}


def echoes(candidate: str, old: str) -> bool:
    """Vrai si ``candidate`` redit ``old`` : même texte, texte contenu, ou recouvrement très fort des mots."""
    a, b = normalize(candidate), normalize(old)
    if not a or not b or b == normalize(TOMBSTONE):
        return False
    if b in a or (len(a) >= 12 and a in b):
        return True
    ta, tb = tokens(candidate), tokens(old)
    return bool(tb) and len(ta & tb) / len(tb) >= 0.85 and len(ta & tb) / max(1, len(ta)) >= 0.6


def chunk_holds(chunk: str, old: str, gone: set[str] | None = None) -> bool:
    """Vrai si un extrait brut contient encore l'ancienne valeur (l'extrait est plus long que le fait : on
    compte la part des mots du fait retrouvés, et, pour une correction, les mots qui ont disparu du fait)."""
    old_tokens, chunk_tokens = tokens(old), tokens(chunk)
    if not old_tokens or not chunk_tokens:
        return False
    if len(old_tokens & chunk_tokens) / len(old_tokens) < 0.6:
        return False
    return gone is None or (bool(gone) and gone <= chunk_tokens)


def author_of(item: dict) -> str | None:
    for tag in item.get("tags") or []:
        if isinstance(tag, str) and tag.lower().startswith("auteur:"):
            return tag.split(":", 1)[1].strip() or None
    meta = item.get("metadata") or {}
    value = meta.get("auteur") if isinstance(meta, dict) else None
    return str(value) if value else None


def safe_source_label(item: dict) -> str | None:
    """Étiquette de source déclarée par l'agent, SEULEMENT si elle ressemble à un émetteur (liste blanche)."""
    meta = item.get("metadata") or {}
    label = meta.get("source") if isinstance(meta, dict) else None
    if isinstance(label, str) and SOURCE_LABEL_RE.match(label.strip()) and "@" not in label:
        return label.strip()
    return None


def day(iso: str | None) -> str:
    return (iso or "")[:10]


@dataclass
class Memoire:
    config: MemoireConfig
    console: Console
    now: Callable[[], float] = time.time
    sleep: Callable[[float], None] = time.sleep
    _locks: dict = field(default_factory=dict)
    _locks_guard: threading.Lock = field(default_factory=threading.Lock)

    # --- accès / droits --------------------------------------------------------
    def member(self, login: str) -> bool:
        return login in self.config.banks

    def bank_for(self, login: str, zone: str) -> str:
        if not self.member(login):
            raise MemoireError(403, "ce compte n'a pas de mémoire sur cette instance")
        if zone == "perso":
            return self.config.banks[login]
        if zone == "equipe":
            raise MemoireError(404, "pas de mémoire d'équipe sur cette installation personnelle")
        raise MemoireError(400, "zone inconnue : « perso » ou « equipe »")

    def _lock(self, bank: str) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault(bank, threading.Lock())

    @staticmethod
    def rights(zone: str, item: dict, login: str, admin: bool) -> dict:
        if zone == "perso":
            return {"corriger": True, "oublier": True, "raison": "Souvenir privé : vous seul pouvez le modifier."}
        author = author_of(item)
        if admin or author == login:
            why = "Vous en êtes l'auteur." if author == login else "Droit d'administrateur."
            return {"corriger": True, "oublier": True, "raison": why}
        who = author or "auteur inconnu"
        return {"corriger": False, "oublier": False,
                "raison": f"Seuls l'auteur ({who}) et un administrateur peuvent modifier un fait d'équipe."}

    # --- lecture ---------------------------------------------------------------
    def _get(self, bank: str, path: str) -> tuple[int, dict]:
        return self.console.call("GET", f"/v1/default/banks/{bank}{path}")

    def _fetch_unit(self, bank: str, memory_id: str) -> dict:
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", memory_id or ""):
            raise MemoireError(400, "identifiant de souvenir invalide")
        status, item = self._get(bank, f"/memories/{memory_id}")
        if status == 404:
            raise MemoireError(404, "souvenir introuvable")
        if status != 200:
            raise MemoireError(502, "le moteur de mémoire a refusé la lecture")
        if item.get("type") not in ("world", "experience") or item.get("state", "valid") != "valid":
            raise MemoireError(404, "souvenir introuvable")
        return item

    def _list_units(self, bank: str, query: str = "", limit: int = MAX_FACTS, **filters) -> list[dict]:
        out: list[dict] = []
        offset = 0
        while len(out) < limit:
            params = {"limit": PAGE, "offset": offset, "state": "valid"}
            params.update(filters)
            if query:
                params["q"] = query
            qs = "&".join(f"{k}={urllib.parse.quote(str(v), safe='')}" for k, v in params.items())
            status, page = self._get(bank, f"/memories/list?{qs}")
            if status != 200:
                raise MemoireError(502, "le moteur de mémoire a refusé la liste")
            items = page.get("items") or []
            out.extend(items)
            offset += PAGE
            if len(items) < PAGE or offset >= (page.get("total") or 0):
                break
        return out[:limit]

    def view(self, zone: str, item: dict, login: str, admin: bool, shared: int | None = None) -> dict:
        text = clean_text(item.get("text", ""))
        author = author_of(item)
        rights = self.rights(zone, item, login, admin)
        if zone == "perso":
            source = {"disponible": bool(item.get("document_id")),
                      "libelle": "Échange avec votre agent du " + (day(item.get("date") or item.get("mentioned_at")) or "?"),
                      "extrait_url": bool(item.get("document_id"))}
        else:
            label = safe_source_label(item)
            who = author or "un agent de l'équipe"
            source = {"disponible": False,
                      "libelle": (f"Déposé par {who} le {day(item.get('date') or item.get('mentioned_at')) or '?'}"
                                  + (f" ({label})" if label else "")
                                  + ". Le message d'origine reste privé et n'est jamais affiché."),
                      "extrait_url": False}
        return {"id": item["id"], "zone": zone, "portee": "privé" if zone == "perso" else "équipe",
                "texte": text, "empreinte": fingerprint(item.get("text", "")),
                "date": day(item.get("date") or item.get("mentioned_at")), "auteur": author,
                "source": source, "droits": rights, "souvenirs_meme_source": shared}

    def list_facts(self, login: str, admin: bool, zone: str = "tout", query: str = "") -> dict:
        zones = ["perso"] if zone in ("", "tout", "all") else [zone]
        facts, notes = [], []
        for z in zones:
            bank = self.bank_for(login, z)
            try:
                units = self._list_units(bank, query=query[:100])
            except MemoireError as exc:
                notes.append({"zone": z, "erreur": exc.message})
                continue
            kept = [u for u in units if u.get("fact_type") in ("world", "experience")
                    and clean_text(u.get("text", "")) not in ("", TOMBSTONE)]
            per_doc: dict[str, int] = {}
            for u in kept:
                if u.get("document_id"):
                    per_doc[u["document_id"]] = per_doc.get(u["document_id"], 0) + 1
            for u in kept:
                # Le nombre de faits issus du même échange, pour que la confirmation dise ce que la source emporte.
                others = per_doc.get(u.get("document_id"), 1) - 1 if u.get("document_id") else 0
                facts.append(self.view(z, u, login, admin, others))
        facts.sort(key=lambda f: f["date"], reverse=True)
        return {"faits": facts, "alertes": notes, "compte": login,
                "zones": {"perso": "Mémoire privée : visible de vous seul"}, "equipe": False}

    def source_excerpt(self, login: str, memory_id: str) -> dict:
        """Extrait de l'échange d'origine d'un souvenir PRIVÉ du compte connecté. Jamais pour l'équipe."""
        bank = self.bank_for(login, "perso")
        item = self._fetch_unit(bank, memory_id)
        doc = item.get("document_id")
        if not doc or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,199}", doc):
            return {"disponible": False, "libelle": "Source non conservée pour ce souvenir."}
        status, page = self._get(bank, f"/documents/{doc}/chunks")
        if status != 200:
            return {"disponible": False, "libelle": "Source indisponible."}
        chunk_id = item.get("chunk_id")
        for chunk in page.get("items") or []:
            if chunk.get("chunk_id") == chunk_id:
                text = " ".join(str(chunk.get("chunk_text", "")).split())
                return {"disponible": True, "extrait": text[:400] + ("…" if len(text) > 400 else ""),
                        "libelle": "Extrait de votre échange d'origine (visible de vous seul)."}
        return {"disponible": False, "libelle": "Source indisponible."}

    # --- preuves relues dans le moteur ------------------------------------------
    def _recall(self, bank: str, query: str) -> dict:
        status, data = self.console.call("POST", f"/v1/default/banks/{bank}/memories/recall",
                                         {"query": query[:500], "max_tokens": 4000, "budget": "mid",
                                          "types": ["world", "experience", "observation"],
                                          "include": {"chunks": {"max_tokens": 4000}}})
        if status != 200:
            raise MemoireError(502, "le moteur de mémoire a refusé le rappel de contrôle")
        return data

    def _observations_citing(self, bank: str, memory_id: str) -> int | None:
        """Nombre d'observations qui citent encore ce souvenir ; None si la liste dépasse la borne (non vérifié)."""
        try:
            obs = self._list_units(bank, limit=1000, type="observation")
        except MemoireError:
            return None
        if len(obs) >= 1000:
            return None
        return sum(1 for o in obs if memory_id in (o.get("source_memory_ids") or []))

    def _probe(self, bank: str, memory_id: str, old_text: str, new_text: str | None) -> dict:
        """Interroge le moteur sur l'ancienne valeur. ``new_text`` vaut None pour un oubli."""
        data = self._recall(bank, clean_text(old_text))
        gone_words = tokens(old_text) - tokens(new_text or "")
        recalled = []
        for r in data.get("results") or []:
            text = r.get("text", "")
            if r.get("id") == memory_id and new_text is None:
                recalled.append(r.get("id"))
            elif new_text is None and echoes(text, old_text):
                recalled.append(r.get("id"))
            elif new_text is not None and r.get("id") != memory_id and gone_words and echoes(text, old_text) \
                    and gone_words & tokens(text):
                recalled.append(r.get("id"))
        cited = self._observations_citing(bank, memory_id) if new_text is None else 0
        stale_obs = 0
        if new_text is not None and gone_words:
            for r in data.get("results") or []:
                if r.get("type") == "observation" and gone_words & tokens(r.get("text", "")) \
                        and tokens(old_text) & tokens(r.get("text", "")):
                    stale_obs += 1
        chunks = [c.get("text", "") for c in (data.get("chunks") or {}).values()] if isinstance(data.get("chunks"), dict) else []
        raw_kept = any(chunk_holds(c, old_text, None if new_text is None else gone_words) for c in chunks)
        return {"rappelee": len(recalled) + stale_obs, "observations_liees": cited, "source_brute_conservee": raw_kept}

    def _verify(self, bank: str, memory_id: str, old_text: str, new_text: str | None) -> dict:
        deadline = self.now() + self.config.verify_seconds
        probe = self._probe(bank, memory_id, old_text, new_text)
        while (probe["rappelee"] or probe["observations_liees"]) and self.now() < deadline:
            self.sleep(self.config.poll_seconds)
            probe = self._probe(bank, memory_id, old_text, new_text)
        return probe

    # --- écritures ---------------------------------------------------------------
    def _authorize(self, login: str, admin: bool, zone: str, memory_id: str, fingerprint_given: str,
                   confirmed: bool, action: str) -> tuple[str, dict]:
        bank = self.bank_for(login, zone)
        if confirmed is not True:
            raise MemoireError(400, "confirmation requise")
        item = self._fetch_unit(bank, memory_id)
        rights = self.rights(zone, item, login, admin)
        if not rights[action]:
            raise MemoireError(403, rights["raison"])
        if not fingerprint_given or fingerprint_given != fingerprint(item.get("text", "")):
            raise MemoireError(409, "le souvenir a changé depuis l'affichage : rechargez la liste")
        return bank, item

    def correct(self, login: str, admin: bool, zone: str, memory_id: str, fingerprint_given: str,
                new_text: str, confirmed: bool) -> dict:
        new_text = (new_text or "").strip()
        if not 3 <= len(new_text) <= MAX_TEXT or "\x00" in new_text:
            raise MemoireError(400, f"texte invalide : entre 3 et {MAX_TEXT} caractères")
        if zone == "equipe" and (len(MAIL_HEADER_RE.findall(new_text)) >= 2 or SECRET_RE.search(new_text)):
            raise MemoireError(422, "un courrier entier ou un secret ne se verse pas dans la mémoire d'équipe")
        bank, item = self._authorize(login, admin, zone, memory_id, fingerprint_given, confirmed, "corriger")
        old_text = item.get("text", "")
        if clean_text(old_text) == new_text:
            raise MemoireError(400, "le texte est identique : rien à corriger")
        with self._lock(bank):
            status, _ = self.console.call("PATCH", f"/v1/default/banks/{bank}/memories/{memory_id}",
                                          {"text": new_text})
            if status != 200:
                raise MemoireError(502, "le moteur de mémoire a refusé la correction")
            proof = self._verify(bank, memory_id, old_text, new_text)
            fresh = self._fetch_unit(bank, memory_id)
        return {"ok": True, "fait": self.view(zone, fresh, login, admin),
                "verification": self._proof(proof, replaced=True)}

    def forget(self, login: str, admin: bool, zone: str, memory_id: str, fingerprint_given: str,
               confirmed: bool, purge_source: bool = False) -> dict:
        bank, item = self._authorize(login, admin, zone, memory_id, fingerprint_given, confirmed, "oublier")
        old_text = item.get("text", "")
        doc = item.get("document_id")
        if doc and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,199}", doc):
            doc = None  # identifiant de document inhabituel : on n'y touche pas, la limite sera signalée
        with self._lock(bank):
            base = f"/v1/default/banks/{bank}"
            # 1. Le contenu est écrasé AVANT l'invalidation : l'invalidation seule garderait le texte « pour audit ».
            status, _ = self.console.call("PATCH", f"{base}/memories/{memory_id}",
                                          {"text": TOMBSTONE, "context": "", "entities": [], "resolve_entities": False})
            if status != 200:
                raise MemoireError(502, "le moteur de mémoire a refusé l'effacement du texte")
            status, _ = self.console.call("PATCH", f"{base}/memories/{memory_id}",
                                          {"state": "invalidated", "reason": "oubli demandé"})
            if status != 200:
                raise MemoireError(502, "le moteur de mémoire a refusé le retrait du souvenir")
            # 2. Le texte brut de l'échange : supprimé s'il ne porte plus rien d'autre, ou sur demande explicite.
            siblings = 0
            if doc:
                siblings = len([u for u in self._list_units(bank, document_id=doc, limit=PAGE)
                                if u.get("id") != memory_id and u.get("fact_type") in ("world", "experience")])
            source_deleted = False
            if doc and (purge_source or siblings == 0):
                status, _ = self.console.call("DELETE", f"{base}/documents/{doc}")
                source_deleted = status == 200
            proof = self._verify(bank, memory_id, old_text, None)
        out = self._proof(proof, replaced=False)
        out["source_supprimee"] = source_deleted
        out["souvenirs_emportes_avec_la_source"] = siblings if source_deleted else 0
        if not source_deleted:
            out["source_brute"] = ("conservée : l'échange d'origine porte encore "
                                   f"{siblings} autre(s) souvenir(s). Oubliez avec la source pour l'effacer aussi."
                                   if siblings else "conservée (suppression de la source refusée par le moteur)")
        return {"ok": True, "verification": out}

    @staticmethod
    def _proof(probe: dict, replaced: bool) -> dict:
        cited = probe["observations_liees"]
        ok = probe["rappelee"] == 0 and cited == 0   # None (liste trop longue) = non vérifié, donc pas prouvé
        out = {"verifie": ok, "ancienne_valeur_rappelee": bool(probe["rappelee"]),
               "observations_liees": cited if cited is not None else "non vérifié"}
        if replaced:
            out["source_brute"] = ("conservée : le texte brut de l'échange d'origine contient encore l'ancienne "
                                   "formulation (le moteur ne la rappelle pas)" if probe["source_brute_conservee"]
                                   else "sans l'ancienne formulation")
        else:
            out["source_brute"] = "conservée" if probe["source_brute_conservee"] else "absente du rappel"
        return out
