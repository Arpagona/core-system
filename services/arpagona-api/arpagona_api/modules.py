"""Prise à modules : les écrans en plus du noyau, lus depuis un dossier.

Un module = un sous-dossier de ARPAGONA_MODULES_DIR (défaut /etc/arpagona/modules) avec un
fichier module.json et son écran. Brancher = poser le dossier ; débrancher = le retirer ou
mettre "actif": false. Le dossier est relu à chaque demande : pas de redémarrage.

Sans dossier ou sans module, la liste est vide et Agent Core reste identique.
Un module au réglage cassé est rendu « ignore » avec sa raison : il ne casse jamais le noyau.
Voir docs/MODULES.md.
"""
from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path

DEFAULT_DIR = "/etc/arpagona/modules"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
# Les écrans du noyau : un module ne peut pas prendre leur nom.
BASE_VIEWS = ("chat", "kanban", "missions", "relances", "memoire", "drafts", "engagements", "audit", "settings")
MAX_TITLE = 40
MAX_MODULE_JSON = 64 * 1024
MAX_MODULES = 50
FILE_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
              ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
              ".svg": "image/svg+xml", ".png": "image/png"}


def _ignored(mid: str, reason: str) -> dict:
    return {"id": mid, "statut": "ignore", "raison": reason}


def _read_one(folder: Path) -> dict | None:
    """Lit un module. Rend None pour un dossier débranché ("actif": false)."""
    mid = folder.name
    if not ID_RE.fullmatch(mid):
        return _ignored(mid[:40], "nom de dossier invalide (minuscules, chiffres, tirets ; 40 caractères au plus)")
    if mid in BASE_VIEWS:
        return _ignored(mid, "ce nom est celui d'un écran du noyau")
    if folder.is_symlink():
        return _ignored(mid, "le dossier du module est un lien symbolique : refusé")
    try:
        if (folder / "module.json").is_symlink():
            return _ignored(mid, "module.json est un lien symbolique : refusé")
        raw = read_file(folder, "module.json", max_size=MAX_MODULE_JSON)
        if raw is None:
            return _ignored(mid, "module.json absent, illisible ou trop gros")
        data = json.loads(raw[0].decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return _ignored(mid, f"module.json illisible : {type(exc).__name__}")
    if not isinstance(data, dict):
        return _ignored(mid, "module.json doit contenir un objet")
    actif = data.get("actif", True)
    if not isinstance(actif, bool):
        return _ignored(mid, "« actif » doit valoir true ou false")
    if not actif:
        return None
    titre = data.get("titre")
    if not isinstance(titre, str) or not titre.strip() or len(titre.strip()) > MAX_TITLE:
        return _ignored(mid, f"« titre » manquant ou trop long ({MAX_TITLE} caractères au plus)")
    ecran = data.get("ecran", "index.html")
    if not isinstance(ecran, str) or not ecran.endswith(".html"):
        return _ignored(mid, "« ecran » doit être un fichier .html du module")
    if resolve_file(folder, ecran) is None:
        return _ignored(mid, f"écran {ecran!r} introuvable dans le dossier du module")
    ordre = data.get("ordre", 100)
    if isinstance(ordre, bool) or not isinstance(ordre, (int, float)):
        return _ignored(mid, "« ordre » doit être un nombre")
    groupe = data.get("groupe", "Modules")
    if not isinstance(groupe, str) or not groupe.strip() or len(groupe.strip()) > MAX_TITLE:
        return _ignored(mid, "« groupe » doit être un court texte")
    return {"id": mid, "statut": "actif", "titre": titre.strip(), "groupe": groupe.strip(), "ordre": ordre,
            "ecran": f"/modules/{mid}/{ecran}"}


def _open_regular(folder: Path, name: str) -> tuple[int, str] | None:
    """Ouvre UNE fois un fichier du module : (descripteur, extension), ou None.

    Aucun lien symbolique n'est suivi (dossier du module, sous-dossiers, fichier) : chaque niveau
    est ouvert avec O_NOFOLLOW depuis le précédent, puis fstat contrôle un fichier ordinaire.
    Pas de resolve() puis lecture : il n'y a pas de fenêtre entre le contrôle et l'ouverture.
    """
    parts = name.split("/")
    if not name or any(p in ("", ".", "..") or "\0" in p for p in parts):
        return None
    suffix = os.path.splitext(parts[-1])[1]
    if suffix not in FILE_TYPES:
        return None
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    dirfd = None
    fd = None
    try:
        dirfd = os.open(folder, flags | os.O_DIRECTORY)
        for part in parts[:-1]:
            nxt = os.open(part, flags | os.O_DIRECTORY, dir_fd=dirfd)
            os.close(dirfd)
            dirfd = nxt
        fd = os.open(parts[-1], flags | os.O_NONBLOCK, dir_fd=dirfd)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            return None
    except (OSError, ValueError):
        if fd is not None:
            os.close(fd)
        return None
    finally:
        if dirfd is not None:
            os.close(dirfd)
    return fd, suffix


def read_file(folder: Path, name: str, max_size: int | None = None) -> tuple[bytes, str] | None:
    """Le contenu d'un fichier du module et son extension, ou None (voir _open_regular)."""
    opened = _open_regular(folder, name)
    if opened is None:
        return None
    fd, suffix = opened
    with os.fdopen(fd, "rb") as fh:
        if max_size is not None and os.fstat(fh.fileno()).st_size > max_size:
            return None
        return fh.read(), suffix


def resolve_file(folder: Path, name: str) -> Path | None:
    """Le chemin d'un fichier du module s'il existe, d'un type servi, sans lien symbolique."""
    opened = _open_regular(folder, name)
    if opened is None:
        return None
    os.close(opened[0])
    return folder / name


def load(modules_dir: Path | None) -> list[dict]:
    """La liste des modules : actifs triés par ordre puis nom, puis les ignorés (avec leur raison)."""
    if modules_dir is None:
        return []
    try:
        folders = sorted(p for p in modules_dir.iterdir() if p.is_dir() and not p.name.startswith("."))
    except OSError:
        return []
    out = []
    for folder in folders[:MAX_MODULES]:
        try:
            item = _read_one(folder)
        except Exception as exc:  # un module ne casse jamais le noyau
            item = _ignored(folder.name[:40], f"erreur de lecture : {type(exc).__name__}")
        if item is not None:
            out.append(item)
    actifs = sorted((m for m in out if m["statut"] == "actif"), key=lambda m: (m["ordre"], m["id"]))
    return actifs + [m for m in out if m["statut"] != "actif"]


def active_folder(modules_dir: Path | None, mid: str) -> Path | None:
    """Le dossier d'un module actif et valide, sinon None (ses fichiers ne sont pas servis)."""
    if modules_dir is None or not ID_RE.fullmatch(mid):
        return None
    for m in load(modules_dir):
        if m["id"] == mid and m["statut"] == "actif":
            return modules_dir / mid
    return None


# --- Relais vers le service d'un module (proposition du 04/12/2026, à relire par Thibaud) -------------
# Un module peut déclarer dans module.json un service local : "service": "http://127.0.0.1:<port>".
# Le noyau relaie alors /api/modules/<id>/<chemin> vers <service>/<chemin>, avec l'identité de la personne
# connectée (jamais celle donnée par le navigateur). Sans "service", rien ne change.
# "public": ["bras/"] : préfixes relayés SANS session web (le service vérifie lui-même son jeton) — pour un
# programme comme le bras d'un PC, qui n'a pas de session de navigateur.
SERVICE_RE = re.compile(r"^http://(127\.0\.0\.1|localhost)(:\d{1,5})?$")
PUBLIC_RE = re.compile(r"^[a-z0-9][a-z0-9_/-]{0,60}/$")
MAX_RELAIS_MO = 512


def service_of(modules_dir: Path | None, mid: str) -> dict | None:
    """Le service déclaré par un module actif : {"url", "public", "taille_max"} ; None sinon."""
    folder = active_folder(modules_dir, mid)
    if folder is None:
        return None
    try:
        data = json.loads((folder / "module.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    url = data.get("service")
    if not isinstance(url, str) or not SERVICE_RE.match(url.rstrip("/")):
        return None
    public = data.get("public", [])
    if not isinstance(public, list) or not all(isinstance(p, str) and PUBLIC_RE.match(p) for p in public):
        public = []
    taille = data.get("taille_max_mo", 64)
    if isinstance(taille, bool) or not isinstance(taille, (int, float)) or not 0 < taille <= MAX_RELAIS_MO:
        taille = 64
    return {"url": url.rstrip("/"), "public": public, "taille_max": int(taille * 1024 * 1024)}


def relay_path_ok(rest: str) -> bool:
    """Un chemin relayable : pas de remontée, pas de caractère de contrôle."""
    if not rest or len(rest) > 1024 or ".." in rest.split("/") or any(ord(c) < 32 for c in rest):
        return False
    return re.fullmatch(r"[A-Za-z0-9_./%:@+-]*", rest.split("?", 1)[0]) is not None
