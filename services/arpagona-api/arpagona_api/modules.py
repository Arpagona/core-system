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
import re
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
    if not ID_RE.match(mid):
        return _ignored(mid[:40], "nom de dossier invalide (minuscules, chiffres, tirets ; 40 caractères au plus)")
    if mid in BASE_VIEWS:
        return _ignored(mid, "ce nom est celui d'un écran du noyau")
    conf = folder / "module.json"
    try:
        if not conf.is_file():
            return _ignored(mid, "module.json absent")
        if conf.stat().st_size > MAX_MODULE_JSON:
            return _ignored(mid, "module.json trop gros")
        data = json.loads(conf.read_text(encoding="utf-8"))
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
    target = resolve_file(folder, ecran)
    if target is None:
        return _ignored(mid, f"écran {ecran!r} introuvable dans le dossier du module")
    ordre = data.get("ordre", 100)
    if isinstance(ordre, bool) or not isinstance(ordre, (int, float)):
        return _ignored(mid, "« ordre » doit être un nombre")
    groupe = data.get("groupe", "Modules")
    if not isinstance(groupe, str) or not groupe.strip() or len(groupe.strip()) > MAX_TITLE:
        return _ignored(mid, "« groupe » doit être un court texte")
    return {"id": mid, "statut": "actif", "titre": titre.strip(), "groupe": groupe.strip(), "ordre": ordre,
            "ecran": f"/modules/{mid}/{ecran}"}


def resolve_file(folder: Path, name: str) -> Path | None:
    """Un fichier du module, jamais en dehors de son dossier, d'un type servi."""
    try:
        root = folder.resolve()
        target = (root / name).resolve()
    except (OSError, RuntimeError):
        return None
    if root not in target.parents or not target.is_file() or target.suffix not in FILE_TYPES:
        return None
    return target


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
    if modules_dir is None or not ID_RE.match(mid):
        return None
    for m in load(modules_dir):
        if m["id"] == mid and m["statut"] == "actif":
            return modules_dir / mid
    return None
