"""mc-telegram-sync — le DM Telegram privé du propriétaire devient une interface du fil Mission Control.

Un seul consommateur Telegram : la passerelle. Ce plugin ne lit jamais Telegram ; il reçoit le message déjà
admis par la passerelle (pre_gateway_dispatch) et le remet à Mission Control (127.0.0.1, jeton local).
Mission Control décide : `handled` (le message est entré dans le fil, la passerelle ne lance pas d'agent) ou
`passthrough` (désactivé, autre destinataire, commande native…). Les réponses reviennent par l'API Bot sortante de MC.

Repli : Mission Control injoignable ou en erreur → la passerelle traite le message comme avant (aucune perte).
Média, voix, document, sticker, localisation, groupes, forums : jamais interceptés.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import socket
import ssl
import urllib.error
import urllib.request
from pathlib import Path

logger = logging.getLogger(__name__)
__version__ = "0.1.0"
TIMEOUT = 10
TEXT_TYPES = {"text", "command"}


def _profile_home(ctx=None) -> Path:
    """Dossier du profil GONA personnel (jeton MC, TLS). La passerelle est partagée (multiplex) : son HERMES_HOME
    est le dossier par défaut, pas celui du profil."""
    return Path(os.environ.get("GONA_MC_PROFILE") or Path.home() / ".hermes/profiles/gpt5").expanduser()


def _enum_value(x):
    return getattr(x, "value", x)


def serves_profile(gateway, src, home: Path) -> bool:
    """La passerelle multiplexe plusieurs profils/bots : seul le profil GONA personnel est concerné. Échec = refus."""
    try:
        return Path(gateway._resolve_profile_home_for_source(src)).resolve() == home.resolve()
    except Exception:
        return False


def eligible(event) -> bool:
    """Seul le texte brut d'un DM privé (pas de fil/forum) peut être envoyé à Mission Control."""
    src = getattr(event, "source", None)
    if src is None or getattr(event, "internal", False):
        return False
    if _enum_value(getattr(src, "platform", None)) != "telegram":
        return False
    if getattr(src, "chat_type", "") != "dm" or getattr(src, "thread_id", None):
        return False
    uid, cid = str(getattr(src, "user_id", "") or ""), str(getattr(src, "chat_id", "") or "")
    if not uid or uid != cid or getattr(src, "is_bot", False):
        return False
    if _enum_value(getattr(event, "message_type", "text")) not in TEXT_TYPES:
        return False
    if getattr(event, "media_urls", None) or getattr(event, "media_types", None):
        return False
    return bool((getattr(event, "text", "") or "").strip())


def _call(home: Path, url: str, payload: dict):
    token = (home / "gona-mission-control" / "token").read_text(encoding="utf-8").strip()
    ctx = None
    if url.startswith("https://"):
        ctx = ssl.create_default_context()
        crt = home / "gona-mission-control" / "tls" / "server.crt"
        if crt.is_file():
            ctx.load_verify_locations(str(crt))
        ctx.check_hostname = False   # boucle locale uniquement
    req = urllib.request.Request(
        url.rstrip("/") + "/api/telegram/inbound", data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Gona": "1", "X-MC-Token": token}, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
        return json.load(resp)


def make_hook(home: Path):
    url = os.environ.get("GONA_MC_URL", "https://127.0.0.1:8710")

    async def on_dispatch(event=None, gateway=None, **_kw):
        if not eligible(event):
            return None
        if not serves_profile(gateway, event.source, home):
            logger.info("mc-telegram-sync : DM texte admis mais profil non servi ; passerelle seule")
            return None
        src = event.source
        payload = {
            "chat_id": str(src.chat_id), "user_id": str(src.user_id), "chat_type": "dm",
            "message_id": str(getattr(event, "message_id", "") or ""), "text": event.text,
            "reply_to_message_id": str(getattr(event, "reply_to_message_id", "") or ""),
            "reply_to_text": getattr(event, "reply_to_text", None),
        }
        last = None
        for _attempt in range(2):   # même identifiant stable : un second essai ne peut pas dupliquer le message
            try:
                answer = await asyncio.to_thread(_call, home, url, payload)
            except (urllib.error.URLError, OSError, ValueError, socket.timeout) as exc:
                last = type(exc).__name__
                continue
            if isinstance(answer, dict) and answer.get("action") == "handled":
                logger.info("mc-telegram-sync : remis à Mission Control (handled%s)",
                            ", doublon" if answer.get("duplicate") else "")
                return {"action": "skip", "reason": "mc-sync"}
            logger.info("mc-telegram-sync : passthrough (%s)", (answer or {}).get("reason") if isinstance(answer, dict) else "réponse inattendue")
            return None
        logger.warning("mc-telegram-sync : Mission Control injoignable (%s) ; la passerelle traite le message", last)
        return None

    return on_dispatch


def register(ctx) -> None:
    ctx.register_hook("pre_gateway_dispatch", make_hook(_profile_home(ctx)))
    logger.info("mc-telegram-sync v%s chargé", __version__)
