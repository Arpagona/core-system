"""Plugin arpagona-core : outils d'engagement pour l'agent, sans accès d'envoi.

Les outils écrivent dans l'API ARPAGONA (boucle locale), qui rattache l'appel à
l'utilisateur par l'identifiant de session Hermès. Aucun outil de ce plugin
n'envoie de message : un brouillon ne peut être envoyé que par l'API, après
validation humaine.
"""
from __future__ import annotations

import json
import re
import os
import urllib.error
import urllib.request
from pathlib import Path

API_URL = os.environ.get("ARPAGONA_API_URL", "http://127.0.0.1:8700")
TOKEN_FILE = os.environ.get("ARPAGONA_SERVICE_TOKEN_FILE", "/etc/arpagona-api/service_token")


def _token() -> str:
    value = os.environ.get("ARPAGONA_SERVICE_TOKEN", "").strip()
    if value:
        return value
    try:
        return Path(TOKEN_FILE).read_text(encoding="ascii").strip()
    except OSError:
        return ""


def _call(method: str, path: str, payload: dict | None, session_id: str) -> str:
    """Appelle l'API ARPAGONA. Toute erreur revient en JSON, jamais en exception."""
    token = _token()
    if not token:
        return json.dumps({"error": "service ARPAGONA non configuré (jeton absent)"})
    if not session_id:
        return json.dumps({"error": "session inconnue : impossible de rattacher l'action à un utilisateur"})
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(API_URL.rstrip("/") + path, data=data, method=method)
    req.add_header("X-Arpagona-Service", token)
    req.add_header("X-Hermes-Session", session_id)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        try:
            return exc.read().decode("utf-8")
        except OSError:
            return json.dumps({"error": f"API ARPAGONA : HTTP {exc.code}"})
    except (urllib.error.URLError, OSError):
        return json.dumps({"error": "API ARPAGONA injoignable"})


def record(args: dict, session_id: str = "", **_kw) -> str:
    payload = {
        "client": args.get("client", ""),
        "sujet": args.get("sujet", ""),
        "decision": args.get("decision", ""),
        "echeance": args.get("echeance", ""),
        "certitude": args.get("certitude", "a_confirmer"),
        "source": args.get("source", ""),
    }
    return _call("POST", "/internal/engagements", payload, session_id)


def listing(args: dict, session_id: str = "", **_kw) -> str:
    return _call("GET", "/internal/engagements", None, session_id)


def draft(args: dict, session_id: str = "", **_kw) -> str:
    payload = {
        "engagement_id": args.get("engagement_id", 0),
        "cible": args.get("cible", ""),
        "corps": args.get("corps", ""),
    }
    return _call("POST", "/internal/drafts", payload, session_id)


def tache_lancer(args: dict, session_id: str = "", **_kw) -> str:
    payload = {"titre": args.get("titre", ""), "condition_fin": args.get("condition_fin", ""),
               "brief": args.get("brief", "")}
    return _call("POST", "/internal/tasks", payload, session_id)


def tache_question(args: dict, session_id: str = "", **_kw) -> str:
    return _call("POST", "/internal/tasks/question", {"question": args.get("question", ""),
                                                     "consequences": args.get("consequences", "")}, session_id)


def tache_progression(args: dict, session_id: str = "", **_kw) -> str:
    return _call("POST", "/internal/tasks/progress", {"steps": args.get("steps"), "next": args.get("next", "")}, session_id)


def tache_repondre(args: dict, session_id: str = "", **_kw) -> str:
    return _call("POST", "/internal/tasks/reply",
                 {"id": args.get("id", 0), "reponse": args.get("reponse", "")}, session_id)


# --- Compta : devis préparés à la voix (brouillons seulement ; validation et envoi restent humains) -----------
ENTITE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")   # les émetteurs existants sont ceux de l'installation : le serveur tranche (404)


def _compta(args: dict, op: str, session_id: str, extra: dict | None = None) -> str:
    entity = str(args.get("entite", "")).strip().lower()
    if not ENTITE_RE.fullmatch(entity):
        return json.dumps({"error": "entite : identifiant d'émetteur de l'installation requis"})
    payload = {k: v for k, v in args.items() if k != "entite" and v not in (None, "")}
    payload.update(extra or {})
    return _call("POST", f"/internal/compta/{entity}/{op}", payload, session_id)


def compta_chercher(args: dict, session_id: str = "", **_kw) -> str:
    return _compta({"entite": args.get("entite"), "q": args.get("nom", "")}, "client_chercher", session_id)


def compta_devis_vocal(args: dict, session_id: str = "", **_kw) -> str:
    a = dict(args)
    if a.get("nouveau_client_nom"):
        a["nouveau_client"] = {"name": a.pop("nouveau_client_nom"), "kind": a.pop("nouveau_client_type", None) or "particulier"}
    a.pop("nouveau_client_type", None)
    return _compta(a, "devis_vocal", session_id)


def compta_devis_corriger(args: dict, session_id: str = "", **_kw) -> str:
    a = dict(args)
    if a.get("ajouter"):
        parts = str(a["ajouter"]).rsplit(":", 2)
        a["ajouter"] = ({"desc": parts[0], "qty": parts[1] if len(parts) == 3 else "1", "pu_ht": parts[-1]}
                        if len(parts) >= 2 else {"desc": str(a["ajouter"])})
    return _compta(a, "devis_corriger", session_id)


def compta_devis_voir(args: dict, session_id: str = "", **_kw) -> str:
    entity = str(args.get("entite", "")).strip().lower()
    try:
        did = int(args.get("id", 0))
    except (TypeError, ValueError):
        did = 0
    if not ENTITE_RE.fullmatch(entity) or did < 1:
        return json.dumps({"error": "entite (identifiant d'émetteur) et id requis"})
    return _call("GET", f"/internal/compta/{entity}/doc/{did}", None, session_id)


def compta_devis_annuler(args: dict, session_id: str = "", **_kw) -> str:
    return _compta({"entite": args.get("entite"), "id": args.get("id")}, "doc_supprimer", session_id)


RECORD_SCHEMA = {
    "name": "arpagona_engagement_record",
    "description": (
        "Consigne un engagement pris avec un client : qui, quel sujet, quelle décision, quelle échéance. "
        "N'appelle cet outil que lorsque l'utilisateur a énoncé la décision et la date. La date doit être "
        "absolue et accompagnée de son fuseau (ex. 2026-11-13T09:00:00+01:00) ; si elle est ambiguë, "
        "demande-la d'abord à l'utilisateur au lieu d'inventer."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "client": {"type": "string", "description": "Nom du client ou du tiers concerné"},
            "sujet": {"type": "string", "description": "Objet de l'engagement (devis, relance, réunion…)"},
            "decision": {"type": "string", "description": "Ce qui a été décidé, en une phrase"},
            "echeance": {"type": "string", "description": "Échéance ISO 8601 avec fuseau, ex. 2026-11-13T09:00:00+01:00"},
            "certitude": {"type": "string", "enum": ["certain", "probable", "a_confirmer"]},
            "source": {"type": "string", "description": "Citation courte de l'échange d'origine"},
        },
        "required": ["client", "sujet", "decision", "echeance", "certitude"],
    },
}

LIST_SCHEMA = {
    "name": "arpagona_engagement_list",
    "description": "Liste les engagements enregistrés de cet utilisateur, avec échéance et statut.",
    "parameters": {"type": "object", "properties": {}},
}

DRAFT_SCHEMA = {
    "name": "arpagona_draft_create",
    "description": (
        "Dépose un brouillon de message pour un engagement. Le brouillon part en attente de validation "
        "humaine : il n'est jamais envoyé par cet outil."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "engagement_id": {"type": "integer", "description": "Identifiant de l'engagement concerné"},
            "cible": {"type": "string", "description": "Adresse courriel exacte du destinataire, prise dans le dossier (jamais un nom, jamais devinée)"},
            "corps": {"type": "string", "description": "Corps du message, prêt à relire"},
        },
        "required": ["engagement_id", "cible", "corps"],
    },
}

TACHE_LANCER_SCHEMA = {
    "name": "arpagona_tache_lancer",
    "description": (
        "Lance une TÂCHE DE FOND suivie dans le chat : un travail long (plus d'une minute) ou indépendant de la "
        "conversation, exécuté par un autre run Hermès sur sa propre session. Réponds ensuite tout de suite à "
        "l'utilisateur, sans attendre le résultat : il arrive dans le fil, rattaché au message d'origine. "
        "Le brief doit être complet et autonome (la tâche ne voit pas la conversation)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "titre": {"type": "string", "description": "Titre court de la tâche (120 caractères max)"},
            "condition_fin": {"type": "string", "description": "Condition de fin vérifiable, en une phrase"},
            "brief": {"type": "string", "description": "Instructions complètes et autonomes pour la tâche"},
        },
        "required": ["titre", "condition_fin", "brief"],
    },
}

TACHE_QUESTION_SCHEMA = {
    "name": "arpagona_tache_question",
    "description": (
        "À utiliser DEPUIS UNE TÂCHE DE FOND seulement : pose une question à l'utilisateur quand sa décision est "
        "indispensable. La décision doit vivre dans l'onglet « À toi » (lot ouvert, carte bloquée kind='needs_input') ; "
        "termine ensuite ton tour sans attendre. Sa réponse reprendra cette session."
    ),
    "parameters": {"type": "object", "properties": {
        "question": {"type": "string", "description": "Question courte, avec réponse simple possible"},
        "consequences": {"type": "string", "description": "Ce qui se passe pour chaque réponse"}},
        "required": ["question"]},
}

TACHE_PROGRESSION_SCHEMA = {
    "name": "arpagona_tache_progression",
    "description": "Depuis la tâche uniquement : publie son plan complet, puis republie après chaque validation réelle.",
    "parameters": {"type": "object", "properties": {
        "steps": {"type": "array", "items": {"type": "object", "properties": {
            "label": {"type": "string"}, "done": {"type": "boolean"}}, "required": ["label", "done"]}},
        "next": {"type": "string", "description": "Prochaine action, si connue"}}, "required": ["steps"]},
}

TACHE_REPONDRE_SCHEMA = {
    "name": "arpagona_tache_repondre",
    "description": (
        "Transmet la réponse de l'utilisateur à une tâche de fond qui l'attend (identifiant #N fourni dans les "
        "consignes). La tâche reprend sur la même session. N'utilise cet outil que si la réponse vise "
        "clairement cette tâche."
    ),
    "parameters": {"type": "object", "properties": {
        "id": {"type": "integer", "description": "Identifiant de la tâche"},
        "reponse": {"type": "string", "description": "Réponse de l'utilisateur, fidèle à ses mots"}},
        "required": ["id", "reponse"]},
}


_ENTITE = {"type": "string", "description": "Identifiant de l'entité émettrice configurée sur cette installation (aucune si Compta vide)"}
_GARDE = (" Tu prépares seulement un BROUILLON : la validation, l'émission et l'envoi sont réservées au titulaire "
          "(bouton « Valider » dans l'onglet Compta) ; ne dis jamais qu'un devis est envoyé ou validé.")

COMPTA_CHERCHER_SCHEMA = {
    "name": "arpagona_compta_chercher",
    "description": "Compta : cherche un client par nom (accents, casse, mots partiels). Liste vide = absent ; plusieurs = homonymes." + _GARDE,
    "parameters": {"type": "object", "properties": {"entite": _ENTITE, "nom": {"type": "string", "description": "Nom du client"}},
                   "required": ["entite", "nom"]},
}

COMPTA_DEVIS_VOCAL_SCHEMA = {
    "name": "arpagona_compta_devis_vocal",
    "description": (
        "Compta : prépare un brouillon de devis à partir d'une demande dictée (« prépare un devis de 300 euros pour un scan 3D chez Atelier Martin »). "
        "Structure la phrase toi-même. Réponse : statut « brouillon_pret » (le devis apparaît dans Compta › Devis préparés ; résume-le à voix haute avec "
        "ses hypothèses) OU statut « question » (client absent, homonyme, nom approchant, montant ou prestation manquant : pose la question, rien n'est créé). "
        "N'invente jamais un client ni un prix." + _GARDE),
    "parameters": {"type": "object", "properties": {
        "entite": _ENTITE,
        "client": {"type": "string", "description": "Nom du client tel que dit"},
        "client_id": {"type": "integer", "description": "Identifiant du client choisi après une question d'homonymes"},
        "nouveau_client_nom": {"type": "string", "description": "Nom complet d'un client à créer, seulement si l'utilisateur le demande"},
        "nouveau_client_type": {"type": "string", "enum": ["pro", "particulier"]},
        "prestation": {"type": "string", "description": "Désignation de la prestation"},
        "montant": {"type": "string", "description": "Montant unitaire en euros (HT sauf si ttc)"},
        "quantite": {"type": "string"}, "ttc": {"type": "boolean", "description": "Le montant dicté est TTC"},
        "delai": {"type": "string"}, "validite_jours": {"type": "integer"},
        "phrase": {"type": "string", "description": "Phrase d'origine, fidèle"}, "demo": {"type": "boolean", "description": "Données [DEMO] seulement"}},
        "required": ["entite"]},
}

COMPTA_DEVIS_CORRIGER_SCHEMA = {
    "name": "arpagona_compta_devis_corriger",
    "description": ("Compta : corrige un devis encore en brouillon (montant, prestation, quantité, remise, ligne ajoutée ou supprimée, client, délai, validité). "
                    "Relis les modifications renvoyées. Une correction annule une validation éventuelle." + _GARDE),
    "parameters": {"type": "object", "properties": {
        "entite": _ENTITE, "id": {"type": "integer", "description": "Identifiant du devis"},
        "montant": {"type": "string"}, "prestation": {"type": "string"}, "quantite": {"type": "string"}, "remise_pct": {"type": "string"},
        "ligne": {"type": "integer", "description": "Numéro de ligne visée (1 par défaut)"}, "supprimer_ligne": {"type": "integer"},
        "ajouter": {"type": "string", "description": "« désignation:quantité:prix »"},
        "client": {"type": "string"}, "client_id": {"type": "integer"}, "delai": {"type": "string"},
        "validite_jours": {"type": "integer"}, "notes": {"type": "string"}},
        "required": ["entite", "id"]},
}

COMPTA_DEVIS_VOIR_SCHEMA = {
    "name": "arpagona_compta_devis_voir",
    "description": "Compta : relit l'état actuel d'un devis (lignes, total, manques)." + _GARDE,
    "parameters": {"type": "object", "properties": {"entite": _ENTITE, "id": {"type": "integer"}}, "required": ["entite", "id"]},
}

COMPTA_DEVIS_ANNULER_SCHEMA = {
    "name": "arpagona_compta_devis_annuler",
    "description": "Compta : supprime un brouillon de devis non numéroté (jamais une pièce émise)." + _GARDE,
    "parameters": {"type": "object", "properties": {"entite": _ENTITE, "id": {"type": "integer"}}, "required": ["entite", "id"]},
}


def register(ctx) -> None:
    ctx.register_tool(name="arpagona_engagement_record", toolset="arpagona", schema=RECORD_SCHEMA,
                      handler=record, description="Consigne un engagement client")
    ctx.register_tool(name="arpagona_engagement_list", toolset="arpagona", schema=LIST_SCHEMA,
                      handler=listing, description="Liste les engagements")
    ctx.register_tool(name="arpagona_draft_create", toolset="arpagona", schema=DRAFT_SCHEMA,
                      handler=draft, description="Dépose un brouillon à valider")
    ctx.register_tool(name="arpagona_tache_lancer", toolset="arpagona", schema=TACHE_LANCER_SCHEMA,
                      handler=tache_lancer, description="Lance une tâche de fond suivie")
    ctx.register_tool(name="arpagona_tache_question", toolset="arpagona", schema=TACHE_QUESTION_SCHEMA,
                      handler=tache_question, description="Pose une question depuis une tâche de fond")
    ctx.register_tool(name="arpagona_tache_progression", toolset="arpagona", schema=TACHE_PROGRESSION_SCHEMA,
                      handler=tache_progression, description="Publie le plan vérifié de la tâche")
    ctx.register_tool(name="arpagona_tache_repondre", toolset="arpagona", schema=TACHE_REPONDRE_SCHEMA,
                      handler=tache_repondre, description="Répond à une tâche de fond en attente")
    for schema, handler, text in (
            (COMPTA_CHERCHER_SCHEMA, compta_chercher, "Compta : cherche un client"),
            (COMPTA_DEVIS_VOCAL_SCHEMA, compta_devis_vocal, "Compta : prépare un devis dicté (brouillon)"),
            (COMPTA_DEVIS_CORRIGER_SCHEMA, compta_devis_corriger, "Compta : corrige un devis brouillon"),
            (COMPTA_DEVIS_VOIR_SCHEMA, compta_devis_voir, "Compta : relit un devis"),
            (COMPTA_DEVIS_ANNULER_SCHEMA, compta_devis_annuler, "Compta : supprime un brouillon")):
        ctx.register_tool(name=schema["name"], toolset="arpagona", schema=schema, handler=handler, description=text)
