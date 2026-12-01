"""Relances de devis : détection des échéances, vérification des réponses, destinataire exact.

Règles (décisions du lot « relances au bon destinataire ») :
- Un devis arrivé à son échéance de relance n'est proposé que si on SAIT qu'aucune réponse n'est arrivée.
  Source absente ou périmée = « inconnu » = pas de relance (« à vérifier »).
- L'adresse vient du dossier du devis, telle quelle. Jamais déduite d'un nom.
- Plusieurs contacts (ou homonymes) : l'humain choisit. Adresse manquante ou invalide : blocage.
- Rien ne part ici : on prépare un brouillon, l'approbation et l'envoi restent des gestes humains.
"""
from __future__ import annotations

import os
from datetime import datetime
from zoneinfo import ZoneInfo

from .engagements import mail_fingerprint
from .mailer import MailError, mailbox

TZ = ZoneInfo(os.environ.get("ARPAGONA_TZ", "Europe/Paris"))
DEFAULT_MAX_AGE_S = 24 * 3600.0
MAX_SNOOZE_DAYS = 60

STATES = {"recue": "reponse_recue", "aucune": "proposee", "inconnu": "a_verifier"}


class RelanceError(Exception):
    def __init__(self, status: int, message: str, extra: dict | None = None):
        super().__init__(message)
        self.status, self.extra = status, extra or {}


def normalize(name: str) -> str:
    return " ".join((name or "").casefold().split())


def reply_state(store, quote, now: float, max_age_s: float):
    """('recue', ligne) | ('aucune', None) | ('inconnu', None).

    « aucune » exige une preuve récente d'absence : flux de réponses synchronisé, ou confirmation
    humaine, de moins de `max_age_s`. Sans preuve, l'état est « inconnu » — jamais « aucune ».
    """
    replies = store.replies_since(quote["id"], quote["sent_at"])
    if replies:
        return "recue", replies[-1]
    since = now - max_age_s
    if store.feed_fresh(quote["user_id"], since) or (quote["attested_at"] is not None and quote["attested_at"] >= since):
        return "aucune", None
    return "inconnu", None


def parse_contacts(raw) -> list[tuple[str, str | None]]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= 20:
        raise RelanceError(422, "contacts : au moins un contact (20 au plus)")
    out: list[tuple[str, str | None]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise RelanceError(422, "contact invalide")
        name = str(item.get("nom", "")).strip()
        if not name or len(name) > 200:
            raise RelanceError(422, "contact : nom manquant")
        email = item.get("courriel")
        if email is None or (isinstance(email, str) and not email.strip()):
            out.append((name, None))
            continue
        try:
            out.append((name, mailbox(str(email).strip())))
        except MailError:
            raise RelanceError(422, f"contact « {name} » : adresse courriel invalide (adresse exacte requise)") from None
    return out


def contact_views(store, quote) -> list[dict]:
    contacts = store.quote_contacts(quote["id"])
    names = [normalize(c["name"]) for c in contacts]
    return [{"id": c["id"], "nom": c["name"], "courriel": c["email"],
             "homonyme": names.count(normalize(c["name"])) > 1} for c in contacts]


def followup_view(store, quote, fu, contacts: list[dict]) -> dict | None:
    if fu is None:
        return None
    status = fu["status"]
    blocage = None
    if status == "proposee":
        if not any(c["courriel"] for c in contacts):
            blocage = "adresse manquante"
        actions = ["preparer", "reporter"] if not blocage else ["reporter"]
    elif status == "a_verifier":
        actions = ["confirmer", "reporter"]
    elif status == "reportee":
        actions = ["reporter"]
    else:
        actions = []
    return {"id": fu["id"], "statut": status, "actions": actions, "blocage": blocage,
            "choix_obligatoire": len(contacts) > 1, "reporte_jusqu_au": fu["snooze_until"],
            "contact_id": fu["contact_id"], "draft_id": fu["draft_id"]}


def signal_text(store, quote) -> str:
    """Message spontané : ce qui est proposé, pour quel devis, à quelle adresse. Rien n'est envoyé."""
    contacts = contact_views(store, quote)
    sent = datetime.fromtimestamp(quote["sent_at"], TZ).strftime("%d/%m/%Y")
    head = (f"📬 Relance à proposer — devis {quote['ref']} ({quote['client']}), envoyé le {sent} : "
            "aucune réponse reçue (vérifié).")
    with_mail = [c for c in contacts if c["courriel"]]
    if not with_mail:
        body = "Blocage : adresse manquante au dossier. Complétez le dossier, aucune adresse n'est devinée."
    elif len(contacts) > 1:
        body = ("Plusieurs contacts au dossier : vous devez choisir le destinataire. "
                + " / ".join(f"{c['nom']} <{c['courriel'] or 'adresse manquante'}>" for c in contacts) + ".")
    else:
        body = f"Destinataire du dossier : {contacts[0]['nom']} <{contacts[0]['courriel']}>."
    return (f"{head}\n{body}\nOuvrez « Relances » pour préparer le brouillon ou reporter. "
            "Rien n'est envoyé sans votre approbation.")


# --- passage périodique ---------------------------------------------------------
def scan_user(store, user_id: int, now: float, max_age_s: float) -> dict:
    stats = {"proposees": 0, "a_verifier": 0, "reponses": 0, "annulees": 0}
    for quote in store.due_quotes(user_id, now):
        state, _ = reply_state(store, quote, now, max_age_s)
        fu = store.followup_for_quote(quote["id"])
        wanted = STATES[state]
        if fu is None:
            if store.ensure_followup(quote["id"], user_id, wanted, now):
                store.audit(user_id, "relance_" + wanted, f"devis {quote['ref']}")
                _count(stats, wanted)
            continue
        status = fu["status"]
        if status in ("envoyee", "reponse_recue"):
            continue
        if status == "preparee":
            if state == "recue" and fu["draft_id"] and store.cancel_draft_for_reply(fu["draft_id"], now):
                store.audit(user_id, "relance_annulee_reponse", f"devis {quote['ref']}")
                stats["annulees"] += 1
            continue
        if status == "reportee" and (fu["snooze_until"] or 0) > now:
            if state == "recue" and store.set_followup_status(fu["id"], "reponse_recue", ("reportee",), now):
                store.audit(user_id, "relance_reponse_recue", f"devis {quote['ref']}")
                stats["reponses"] += 1
            continue
        if wanted != status and store.set_followup_status(fu["id"], wanted, (status,), now):
            store.audit(user_id, "relance_" + wanted, f"devis {quote['ref']}")
            _count(stats, wanted)
    _announce(store, user_id, now, max_age_s, stats)
    return stats


def _announce(store, user_id: int, now: float, max_age_s: float, stats: dict) -> None:
    """Signal spontané dans la conversation pour chaque relance proposée, une fois par proposition."""
    stats.setdefault("signaux", 0)
    for quote in store.due_quotes(user_id, now):
        fu = store.followup_for_quote(quote["id"])
        if fu is None or fu["status"] != "proposee":
            continue
        state, _ = reply_state(store, quote, now, max_age_s)
        if state != "aucune":  # le doute ou une réponse reçue ne font jamais de signal
            continue
        if store.notify_followup(fu, signal_text(store, quote), now):
            store.audit(user_id, "relance_signalee", f"devis {quote['ref']}")
            stats["signaux"] += 1


def _count(stats: dict, wanted: str) -> None:
    key = {"proposee": "proposees", "a_verifier": "a_verifier", "reponse_recue": "reponses"}[wanted]
    stats[key] += 1


# --- actions humaines -----------------------------------------------------------
def prepare(store, user, followup_id: int, contact_id, now: float, max_age_s: float, sender: str) -> tuple[int, int, bool]:
    """Prépare le brouillon. Renvoie (draft_id, http, déjà_fait)."""
    fu = store.followup(followup_id)
    if fu is None or fu["user_id"] != user["id"]:
        raise RelanceError(404, "relance inconnue")
    quote = store.quote(fu["quote_id"])
    if fu["status"] == "preparee" and fu["draft_id"]:
        return int(fu["draft_id"]), 200, True  # rejouer le geste ne crée rien de plus
    if fu["status"] == "reponse_recue":
        raise RelanceError(409, "le client a déjà répondu : aucune relance")
    if fu["status"] in ("envoyee",):
        raise RelanceError(409, "relance déjà envoyée")
    # Vérification au moment de préparer (une réponse a pu arriver depuis le dernier passage).
    state, _ = reply_state(store, quote, now, max_age_s)
    if state == "recue":
        store.set_followup_status(fu["id"], "reponse_recue", ("proposee", "a_verifier", "reportee"), now)
        store.audit(user["id"], "relance_reponse_recue", f"devis {quote['ref']}")
        raise RelanceError(409, "le client a répondu : relance annulée")
    if state == "inconnu":
        if fu["status"] == "proposee":
            store.set_followup_status(fu["id"], "a_verifier", ("proposee",), now)
        raise RelanceError(409, "réponse du client non vérifiable (source absente ou périmée) : "
                                "vérifiez votre boîte puis confirmez « aucune réponse reçue »")
    if fu["status"] == "reportee" and (fu["snooze_until"] or 0) > now:
        raise RelanceError(409, "relance reportée : elle reviendra à la date choisie")
    if fu["status"] in ("a_verifier", "reportee"):  # le doute est levé : la proposition redevient disponible
        store.set_followup_status(fu["id"], "proposee", (fu["status"],), now)
    contacts = contact_views(store, quote)
    if not contacts:
        raise RelanceError(422, "adresse manquante : aucun contact dans le dossier du devis")
    if len(contacts) > 1 and contact_id in (None, ""):
        raise RelanceError(422, "choix du destinataire obligatoire : plusieurs contacts au dossier",
                           {"contacts": contacts})
    if contact_id in (None, ""):
        chosen = contacts[0]
    else:
        try:
            wanted = int(contact_id)
        except (TypeError, ValueError):
            raise RelanceError(422, "contact invalide") from None
        chosen = next((c for c in contacts if c["id"] == wanted), None)
        if chosen is None:
            raise RelanceError(422, "ce contact n'appartient pas à ce devis")
    if not chosen["courriel"]:
        raise RelanceError(422, f"adresse manquante pour « {chosen['nom']} » : complétez le dossier, aucune adresse n'est devinée")
    target = mailbox(chosen["courriel"])
    sent = datetime.fromtimestamp(quote["sent_at"], TZ).strftime("%d/%m/%Y")
    body = (f"Bonjour {chosen['nom']},\n\n"
            f"Je me permets de revenir vers vous au sujet de notre devis {quote['ref']} du {sent} ({quote['subject']}).\n"
            "Avez-vous pu en prendre connaissance ? Je reste disponible pour répondre à vos questions "
            "ou ajuster la proposition.\n\nBien cordialement,\n" + user["display_name"])
    subject = f"Relance du devis {quote['ref']}"
    mail_subject = "ARPAGONA — " + subject
    fp = mail_fingerprint(target, mail_subject, body, sender)
    tz = datetime.fromtimestamp(now, TZ).strftime("%z")
    draft_id = store.prepare_followup(
        fu["id"], user["id"], chosen["id"], quote["client"], subject,
        f"Relancer {chosen['nom']} au sujet du devis {quote['ref']} ({quote['subject']})", tz,
        target, body, mail_subject, sender, fp, now)
    if draft_id is None:
        again = store.followup(fu["id"])
        if again and again["status"] == "preparee" and again["draft_id"]:
            return int(again["draft_id"]), 200, True
        raise RelanceError(409, "la relance n'est plus disponible")
    store.audit(user["id"], "relance_preparee", f"devis {quote['ref']} brouillon {draft_id}")
    return draft_id, 201, False


def snooze(store, user, followup_id: int, days, now: float) -> float:
    if type(days) is not int or not 1 <= days <= MAX_SNOOZE_DAYS:
        raise RelanceError(400, f"jours : entier de 1 à {MAX_SNOOZE_DAYS}")
    fu = store.followup(followup_id)
    if fu is None or fu["user_id"] != user["id"]:
        raise RelanceError(404, "relance inconnue")
    until = now + days * 86400
    if not store.set_followup_status(fu["id"], "reportee", ("proposee", "a_verifier", "reportee"), now, until):
        raise RelanceError(409, "cette relance ne peut plus être reportée")
    store.audit(user["id"], "relance_reportee", f"relance {fu['id']} {days} j")
    return until


# --- portes d'approbation et d'envoi ----------------------------------------------
def gate(store, user_id: int, draft_id: int, now: float, max_age_s: float) -> tuple[str, str]:
    """('ok'|'reponse'|'inconnu', message). À appeler avant d'approuver puis avant d'envoyer."""
    fu = store.followup_for_draft(draft_id)
    if fu is None or fu["user_id"] != user_id:
        return "ok", ""
    draft = store.draft(draft_id)
    if draft is not None and draft["status"] == "refuse" and fu["status"] == "reponse_recue":
        return "reponse", "Le client a répondu à ce devis : la relance est annulée, rien n'est envoyé."
    if draft is None or draft["status"] not in ("en_attente", "approuve"):
        return "ok", ""  # déjà décidé ou envoyé : les gardes propres au brouillon répondent
    quote = store.quote(fu["quote_id"])
    state, reply = reply_state(store, quote, now, max_age_s)
    if state == "recue":
        store.cancel_draft_for_reply(draft_id, now)
        store.audit(user_id, "relance_annulee_reponse", f"devis {quote['ref']} brouillon {draft_id}")
        return "reponse", "Le client a répondu à ce devis : la relance est annulée, rien n'est envoyé."
    if state == "inconnu":
        return "inconnu", ("Réponse du client non vérifiable (source absente ou périmée) : "
                           "vérifiez votre boîte, confirmez « aucune réponse reçue » sur le devis, puis réessayez.")
    return "ok", ""
