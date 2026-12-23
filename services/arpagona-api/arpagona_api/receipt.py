"""Reçu de fin de mission : synthèse compacte, calculée à la lecture depuis les tables existantes.

Aucune donnée nouvelle n'est stockée. Le reçu ne recopie jamais le texte du résultat :
il ne garde que des faits (statut, durée, coût, noms d'outils, brouillons, liens publics)
et masque chemins privés et secrets dans tout texte repris de l'utilisateur ou du moteur.
"""
from __future__ import annotations

import re

STATUTS = {"terminee": "terminée", "echouee": "échouée", "arretee": "interrompue", "en_cours": "en cours"}
DECISIONS = {"en_attente": "en attente", "approuve": "accordée", "envoye": "accordée (envoyée)",
             "refuse": "refusée", "echec": "accordée (envoi en échec)"}
_ACCORDEES = {"approuve", "envoye", "echec"}
_TOOL_NAME = re.compile(r"[^A-Za-z0-9_.:-]")

_PATH = re.compile(r"(?:~|(?<![\w/])/(?:home|root|opt|etc|var|usr|srv|tmp|mnt|media|Users|proc|run))[^\s\"'<>)]*")
_KEYED = re.compile(r"(?i)\b(token|jeton|password|passwd|mot de passe|secret|api[_ -]?key|clé|cle|authorization)"
                    r"\b\s*[:=]\s*\S+")
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{6,}")
_PREFIXED = re.compile(r"\b(?:sk|pk|ghp|gho|ghs|github_pat|xox[abp]|AKIA|AIza)[-_A-Za-z0-9]{8,}")
_LONG = re.compile(r"\b[A-Za-z0-9_+/=-]{32,}\b")
_URL = re.compile(r"https://[^\s\"'<>)\]]+")


def scrub(text: str | None, limit: int = 240) -> str:
    """Masque chemins privés et secrets, aplatit les espaces, tronque."""
    out = " ".join(str(text or "").split())
    out = _KEYED.sub(lambda m: m.group(1) + " : [masqué]", out)
    out = _BEARER.sub("[masqué]", out)
    out = _PREFIXED.sub("[masqué]", out)
    out = _PATH.sub("[chemin masqué]", out)
    out = _LONG.sub("[masqué]", out)
    return out if len(out) <= limit else out[:limit - 1].rstrip() + "…"


def tool_name(raw: str) -> str:
    return _TOOL_NAME.sub("", str(raw))[:60]


def public_links(text: str | None, limit: int = 5) -> list[str]:
    """Liens https du résultat, sans requête ni fragment (porteurs fréquents de jetons)."""
    seen: list[str] = []
    for match in _URL.findall(str(text or "")):
        url = match.rstrip(".,;:").split("?", 1)[0].split("#", 1)[0]
        if url not in seen and _LONG.search(url.split("://", 1)[1]) is None:
            seen.append(url)
        if len(seen) >= limit:
            break
    return seen


def _duration(start: float, end: float | None) -> str:
    if end is None:
        return "—"
    seconds = max(0, int(end - start))
    if seconds < 60:
        return f"{seconds} s"
    return f"{seconds // 60} min {seconds % 60:02d} s"


def build_receipt(mission, tools: list[tuple[str, int]], drafts: list, cap_usd: float = 0.0) -> dict | None:
    """Reçu d'une mission clôturée ayant agi ; None si en cours ou sans action/livrable/validation."""
    if mission is None or mission["status"] == "en_cours":
        return None
    liens = public_links(mission["result"])
    if not tools and not drafts and not liens:
        return None  # décision 2 : pas de reçu pour une simple réponse (aucune action, livrable ni validation)
    cost = mission["cost_usd"]
    brouillons = [{"id": d["id"], "cible": scrub(d["target"], 120), "decision": DECISIONS.get(d["status"], d["status"])}
                  for d in drafts]
    accordees = sum(1 for d in drafts if d["status"] in _ACCORDEES)
    refusees = sum(1 for d in drafts if d["status"] == "refuse")
    attente = sum(1 for d in drafts if d["status"] == "en_attente")
    reste: list[str] = []
    if attente:
        reste.append(f"{attente} brouillon(s) attendent votre décision")
    if mission["status"] == "arretee":
        reste.append("mission interrompue : rien n'est relancé automatiquement")
    if mission["status"] == "echouee":
        reste.append("mission échouée : à relancer si besoin")
    depassement = bool(cost is not None and cap_usd and cost > cap_usd)
    if depassement:
        reste.append(f"plafond de {cap_usd:.2f} $ dépassé")
    receipt = {
        "mission": mission["id"], "statut": mission["status"], "statut_libelle": STATUTS.get(mission["status"], mission["status"]),
        "demande": scrub(mission["title"]),
        "debut": mission["created_at"], "fin": mission["ended_at"],
        "duree": _duration(mission["created_at"], mission["ended_at"]),
        "cout_usd": cost, "plafond_usd": cap_usd or None, "depassement_plafond": depassement,
        "outils": [{"nom": name, "appels": count} for name, count in tools],
        "livrables": {"brouillons": brouillons, "liens": liens},
        "approbations": {"demandees": len(drafts), "accordees": accordees, "refusees": refusees, "en_attente": attente},
        "reste": reste,
    }
    receipt["texte"] = render_text(receipt)
    return receipt


def render_text(r: dict) -> str:
    cout = "inconnu" if r["cout_usd"] is None else f"{r['cout_usd']:.4f} $"
    outils = ", ".join(f"{t['nom']} ×{t['appels']}" if t["appels"] > 1 else t["nom"] for t in r["outils"]) or "aucun"
    livrables = [f"brouillon n°{d['id']} → {d['cible']} ({d['decision']})" for d in r["livrables"]["brouillons"]]
    livrables += r["livrables"]["liens"]
    ap = r["approbations"]
    lines = [
        f"Reçu — mission {r['mission']} : {r['statut_libelle']}",
        f"Demande : {r['demande']}",
        f"Durée : {r['duree']} · Coût : {cout}",
        f"Actions : {outils}",
        "Livrables : " + ("; ".join(livrables) if livrables else "aucun"),
        f"Approbations : {ap['demandees']} demandée(s), {ap['accordees']} accordée(s), "
        f"{ap['refusees']} refusée(s), {ap['en_attente']} en attente",
        "En attente : " + ("; ".join(r["reste"]) if r["reste"] else "rien"),
    ]
    return "\n".join(lines)
