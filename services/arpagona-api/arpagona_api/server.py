"""API ARPAGONA : seule surface exposée au navigateur. Relaie le chat vers Hermès en boucle locale."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import hmac
import time
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from . import relances
from .engagements import InvalidEngagement, fingerprint, mail_fingerprint, parse_due, validate_fields
from .hermes import TERMINAL, HermesClient, HermesError
from .mailer import MailError, Mailer, mailbox
from .store import SESSION_TTL_S, Store
from .receipt import build_receipt, tool_name
from .kanban import KanbanClient
from . import media
from .perso import Perso, parse_grants
from .agents import AgentRegistry
from . import compta as compta_lib
from .demo_laura import DemoInactive, DemoLaura
from .demo_pme import DemoPme, DemoPmeErreur, HEURE_DEFAUT as PME_HEURE, SEED_DEFAUT as PME_SEED
from . import bridge_token
from . import costguard
from . import modules as modules_lib
from .memoire import Console as MemoireConsole, Memoire, MemoireConfig, MemoireError
from .tasks import TaskError, TaskService

COOKIE = "arpagona_session"
MAX_BODY = 16 * 1024
MAX_TEXT = 8000
STATIC_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
                ".webmanifest": "application/manifest+json"}
# Fuseau d'affichage des heures : le serveur tourne en UTC, les utilisateurs lisent l'heure de Paris.
DISPLAY_TZ = ZoneInfo(os.environ.get("ARPAGONA_TZ", "Europe/Paris"))
COMMANDS_HELP = ("Commandes : /new ouvre une nouvelle conversation (l'agent repart d'un fil vide) ; "
                 "/status affiche l'état du compte, du moteur et des engagements ; /help affiche cette aide.")
LOGIN_MAX_FAILS = 5
LOGIN_LOCK_S = 60
# Fichiers d'interface dont l'empreinte décide du rechargement des clients déjà ouverts.
UI_FILES = ("index.html", "app.js", "kanban-view.js", "navigation.js", "pilotage.js", "memoire-view.js", "memoire-ui.js", "style.css",
            "theme.css", "socle.css", "theme.js", "markdown.js", "bandeau.js", "composer-menu.js", "send.svg",
            "perso.css", "compta-ui.js", "pdca-ui.js", "pilotage-ui.js", "comptes-rendus.js", "demo-laura.js", "demo-laura.css", "demo-pme.js", "demo-pme.css", "task-tracking.js", "task-tracking.css")
_UI_STAMP: dict[str, object] = {"key": None, "value": ""}


def ui_version(static_dir: Path) -> str:
    """Empreinte courte des fichiers d'interface servis.

    Un client déjà ouvert compare cette valeur : elle change dès qu'un déploiement
    modifie l'interface, sans redémarrage ni cache navigateur à vider.
    Le calcul est mis en cache sur (chemin, date, taille) pour rester gratuit.
    """
    stamps = []
    for name in UI_FILES:
        try:
            info = (static_dir / name).stat()
            stamps.append((name, info.st_mtime_ns, info.st_size))
        except OSError:
            stamps.append((name, 0, 0))
    key = (str(static_dir), tuple(stamps))
    if _UI_STAMP["key"] != key:
        digest = hashlib.sha256()
        for name in UI_FILES:
            digest.update(name.encode())
            try:
                digest.update((static_dir / name).read_bytes())
            except OSError:
                digest.update(b"absent")
        _UI_STAMP.update(key=key, value=digest.hexdigest()[:12])
    return str(_UI_STAMP["value"])


class App:
    def __init__(self, store: Store, hermes: HermesClient, static_dir: Path, cookie_secure: bool,
                 service_token: str = "", session_idle_minutes: int = 240, session_daily_hour: int = 4,
                 now=time.time, max_mission_usd: float = 0.50, max_day_usd: float = 5.00,
                 mailer: Mailer | None = None, max_month_usd: float = costguard.DEFAULT_MONTH_USD,
                 alert_usd: float = costguard.DEFAULT_ALERT_USD, watch_interval_s: float = 3.0,
                 reply_max_age_s: float = relances.DEFAULT_MAX_AGE_S, modules_dir: Path | None = None):
        self.store = store
        self.hermes = hermes
        self.static_dir = static_dir.resolve()
        self.cookie_secure = cookie_secure
        self.service_token = service_token
        if session_idle_minutes < 0 or not -1 <= session_daily_hour <= 23:
            raise ValueError("politique de rotation invalide")
        self.session_idle_minutes = session_idle_minutes
        self.session_daily_hour = session_daily_hour
        self.now = now
        self.max_mission_usd = max(0.0, float(max_mission_usd))
        self.max_day_usd = max(0.0, float(max_day_usd))
        self.mailer = mailer
        # Garde-fous de coût : défauts de l'instance ; chaque compte peut avoir ses propres valeurs.
        self.default_month_usd = max(0.0, float(max_month_usd))
        self.default_alert_usd = max(0.0, float(alert_usd))
        self.watch_interval_s = watch_interval_s
        self.reply_max_age_s = max(60.0, float(reply_max_age_s))  # au-delà, une source ne prouve plus rien
        self._watched: set[tuple[int, str]] = set()
        self._watchers: dict[tuple[int, str], threading.Thread] = {}
        self._watch_stop = threading.Event()
        store.add_closer(self.stop_watchers)  # fermer SQLite arrête d'abord les surveillants
        # Prise à modules (docs/MODULES.md) : None = aucun module, Agent Core identique.
        self.modules_dir = Path(modules_dir) if modules_dir else None
        self.module_key = ""  # secret partagé avec les services des modules (ARPAGONA_MODULES_KEY_FILE)
        self._watch_lock = threading.Lock()
        # Pont vers un second Mission Control (GONA) : clé + comptes autorisés. Vide = pont désactivé.
        self.bridge_key: bytes = b""
        self.bridge_logins: set[str] = set()
        self.demo: DemoLaura | None = None      # mode démo Laura (données fictives) ; None = route absente
        self.demo_logins: set[str] = set()      # seuls comptes autorisés (ARPAGONA_DEMO_LOGINS)
        self.demo_pme: DemoPme | None = None    # PME industrielle fictive (instance dédiée) ; None = route absente
        self.demo_pme_agent_auto = False
        self.demo_pme_agent_lock = threading.Lock()
        self.access_secret = ""                    # secret partagé nginx -> API (Cloudflare Access)
        self.access_logins: dict[str, str] = {}    # adresse Access -> compte du banc
        self.chat_lock = threading.RLock()
        self.tasks = TaskService(self)  # tâches de fond du chat (cloisonnées par compte)
        self.kanban: KanbanClient | None = None
        # Registre d'agents personnels : s'il est chargé, chaque compte n'atteint QUE son propre agent.
        self.agents: AgentRegistry | None = None
        # « Ce que l'agent retient » : console de mémoire (Hindsight). Absente = la vue répond 503, rien d'autre ne change.
        self.memoire: Memoire | None = None
        # Modules personnels par compte (Compta, PDCA, Stratégie) : None = aucun module, toutes les routes répondent 404.
        self.perso: Perso | None = None
        self._fails: dict[str, tuple[int, float]] = {}
        self._fails_lock = threading.Lock()

    def rotation_reason(self, conv) -> str | None:
        messages = self.store.messages(conv["id"])
        done = [m for m in messages if m["status"] == "done"]
        if not done:
            return None
        last = max(m["created_at"] for m in done)
        now = self.now()
        if self.session_idle_minutes and now - last >= self.session_idle_minutes * 60:
            return "idle"
        if self.session_daily_hour >= 0:
            local = datetime.fromtimestamp(now, DISPLAY_TZ)
            boundary = local.replace(hour=self.session_daily_hour, minute=0, second=0, microsecond=0)
            if boundary.timestamp() > now:
                boundary = (local - timedelta(days=1)).replace(hour=self.session_daily_hour, minute=0, second=0, microsecond=0)
            if last < boundary.timestamp():
                return "daily"
        return None

    def handoff(self, conv) -> str | None:
        if not conv["parent_id"]:
            return None
        parent = self.store.conversation_by_id(conv["parent_id"], conv["user_id"])
        if not parent or parent["closed_reason"] not in ("idle", "daily"):
            return None
        if any(m["role"] == "assistant" and m["run_id"] for m in self.store.messages(conv["id"])):
            return None
        opened = datetime.fromtimestamp(parent["created_at"], DISPLAY_TZ).strftime("%d/%m %H:%M")
        reason = "après inactivité" if parent["closed_reason"] == "idle" else "à la frontière quotidienne"
        header = (f"Reprise de conversation : la session précédente (ouverte le {opened}, close {reason}) est archivée. "
                  "Derniers échanges, du plus ancien au plus récent, pour reprendre le fil sans le redemander à l'utilisateur. "
                  "Ne mentionne pas ce changement de session sauf si on te le demande.")
        lines = []
        for m in [m for m in self.store.messages(parent["id"]) if m["status"] == "done"][-8:]:
            text = m["content"]
            if len(text) > 600:
                text = text[:599] + "…"
            lines.append(("Utilisateur : " if m["role"] == "user" else "Agent : ") + text)
        while lines and len(header) + 1 + len("\n".join(lines)) > 4000:
            lines.pop(0)
        return header + ("\n" + "\n".join(lines) if lines else "")

    # --- limitation des essais de connexion -------------------------------
    def login_locked(self, login: str) -> bool:
        with self._fails_lock:
            count, until = self._fails.get(login, (0, 0.0))
            return count >= LOGIN_MAX_FAILS and time.time() < until

    def login_failed(self, login: str) -> None:
        with self._fails_lock:
            count, until = self._fails.get(login, (0, 0.0))
            if time.time() > until:
                count = 0
            self._fails[login] = (count + 1, time.time() + LOGIN_LOCK_S)

    def login_ok(self, login: str) -> None:
        with self._fails_lock:
            self._fails.pop(login, None)

    # --- agent personnel d'un compte ----------------------------------------
    def hermes_for(self, login: str) -> HermesClient | None:
        if self.agents is None:
            return self.hermes
        profile = self.agents.for_login(login)
        return profile.hermes if profile else None

    def kanban_for(self, login: str) -> KanbanClient | None:
        """Kanban d'entreprise : un seul tableau commun, réservé aux comptes qui ont un agent."""
        if self.agents is None:
            return self.kanban
        return self.kanban if self.agents.for_login(login) else None

    def team_logins(self) -> list[str]:
        return self.agents.logins() if self.agents is not None else []

    # --- garde-fous de coût (appliqués par le serveur, jamais par une consigne au modèle) ---
    def tarifs(self) -> tuple[float, float]:
        out = []
        for key, default in (("tarif_in_usd_mtok", costguard.DEFAULT_TARIF_IN),
                             ("tarif_out_usd_mtok", costguard.DEFAULT_TARIF_OUT)):
            value = costguard.valid_amount(_float_or_none(self.store.get_setting(key)), positive=False, maximum=1000.0)
            out.append(default if value is None else value)
        return out[0], out[1]

    def limits_for(self, user_id: int) -> tuple[float, float]:
        """(seuil d'alerte par mission, plafond mensuel) du compte ; 0 = pas de limite."""
        alert, month = self.store.get_limits(user_id)
        return (self.default_alert_usd if alert is None else alert,
                self.default_month_usd if month is None else month)

    def month_start(self) -> float:
        local = datetime.fromtimestamp(self.now(), DISPLAY_TZ)
        return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()

    def month_spent(self, user_id: int) -> float:
        return self.store.cost_since(self.month_start(), user_id)

    def hard_limit(self, mission) -> tuple[float | None, str | None]:
        """Plafond dur applicable à une mission : le plus bas entre plafond de mission et reste du mois."""
        limit, which = None, None
        if self.max_mission_usd:
            limit, which = self.max_mission_usd, "depassement_plafond"
        month = self.limits_for(mission["user_id"])[1]
        if month:
            remaining = max(0.0, month - self.month_spent(mission["user_id"]))
            if limit is None or remaining < limit:
                limit, which = remaining, "plafond_mensuel"
        return limit, which

    def mission_session(self, mission) -> str | None:
        if mission["task_id"]:  # tâche de fond : session propre, pas celle de la conversation
            task = self.store.task(mission["task_id"], mission["user_id"])
            return task["hermes_session_id"] if task else None
        conv = self.store.conversation_by_id(mission["conversation_id"], mission["user_id"])
        return conv["hermes_session_id"] if conv else None

    def session_cost(self, hermes: HermesClient, mission) -> float | None:
        """Coût estimé de l'exécution en cours, d'après les compteurs de session du moteur (borne basse)."""
        if mission["tok_in0"] is None or mission["tok_out0"] is None:
            return None
        sid = self.mission_session(mission)
        counters = hermes.session_counters(sid) if sid else None
        if counters is None:
            return None
        tin, tout = self.tarifs()
        return costguard.estimate_usd(counters["input"] - mission["tok_in0"],
                                      counters["output"] - mission["tok_out0"], tin, tout)

    def enforce_once(self, mission_id: int, hermes: HermesClient) -> str | None:
        """Un contrôle de coût. Renvoie 'plafond', 'seuil' ou None.

        Plafond dur franchi : le serveur arrête l'exécution côté moteur. Seuil d'alerte franchi : simple
        avertissement (non bloquant), consigné une seule fois ; la mission continue.
        """
        mission = self.store.mission(mission_id)
        if mission is None or mission["status"] != "en_cours":
            return None
        running = self.session_cost(hermes, mission)
        if running is None:
            return None
        spent = running
        limit, which = self.hard_limit(mission)
        if limit is not None and spent >= limit:
            if self.store.set_stop_reason_once(mission_id, which or "depassement_plafond"):
                self.store.audit(mission["user_id"], "mission_plafond_applique",
                                 f"mission {mission_id} {spent:.4f} USD >= {limit:.4f} ({which})")
            if not hermes.stop(mission["run_id"]):
                self.store.audit(mission["user_id"], "mission_arret_plafond_non_confirme", str(mission_id))
            return "plafond"
        alert = self.limits_for(mission["user_id"])[0]
        if alert and spent >= alert and self.store.mission_flag(mission_id, None, "alerte"):
            self.store.audit(mission["user_id"], "mission_seuil_franchi",
                             f"mission {mission_id} {spent:.4f} USD >= {alert:.4f}")
            return "seuil"
        return None

    def start_watch(self, mission_id: int, hermes: HermesClient) -> None:
        mission = self.store.mission(mission_id)
        if mission is None or not mission["run_id"] or self.watch_interval_s <= 0:
            return
        if self._watch_stop.is_set():  # arrêt en cours : aucun nouveau surveillant
            return
        key = (mission_id, mission["run_id"])
        with self._watch_lock:
            if key in self._watched:
                return
            self._watched.add(key)
            thread = threading.Thread(target=self._watch, args=(key, hermes),
                                      name=f"cout-{mission_id}", daemon=True)
            self._watchers[key] = thread
        thread.start()

    def stop_watchers(self, timeout_s: float = 5.0) -> int:
        """Arrête les surveillants et attend leur fin bornée ; renvoie le nombre de threads encore vivants (0 = tous arrêtés).

        Enregistré comme closer sur le Store : `store.close()` l'appelle avant de fermer SQLite.
        """
        self._watch_stop.set()
        with self._watch_lock:
            threads = list(self._watchers.values())
        deadline = time.time() + max(0.0, timeout_s)
        for thread in threads:
            if thread is not threading.current_thread():
                thread.join(max(0.0, deadline - time.time()))
        return sum(1 for thread in threads if thread.is_alive())

    def _watch(self, key: tuple[int, str], hermes: HermesClient) -> None:
        mission_id, run_id = key
        deadline = time.time() + 6 * 3600
        try:
            while time.time() < deadline and not self._watch_stop.is_set():
                try:
                    mission = self.store.mission(mission_id)
                except sqlite3.ProgrammingError:  # base déjà fermée : plus rien à surveiller
                    return
                if mission is None or mission["status"] != "en_cours" or mission["run_id"] != run_id:
                    return
                try:
                    if hermes.run_status(run_id).get("status") in TERMINAL:
                        message = self.store.message_for_run(run_id)
                        if message is not None:
                            self.settle_from_engine(message["id"], run_id, hermes)
                        else:
                            self.tasks.settle_run(run_id, hermes)
                        return
                    self.enforce_once(mission_id, hermes)
                except HermesError:
                    pass
                except Exception:  # la surveillance ne doit jamais mourir sur une erreur isolée
                    pass
                if self._watch_stop.wait(self.watch_interval_s):  # réveil immédiat à l'arrêt
                    return
        finally:
            with self._watch_lock:
                self._watched.discard(key)
                self._watchers.pop(key, None)

    def resume_watchers(self) -> int:
        """Au démarrage : reprend la surveillance des missions encore en cours."""
        count = 0
        for mission in self.store.active_missions():
            owner = self.store.user_by_id(mission["user_id"])
            hermes = self.hermes_for(owner["login"]) if owner else None
            if hermes is not None:
                self.start_watch(mission["id"], hermes)
                count += 1
        return count

    def alert_notice(self, mission) -> str | None:
        """Avertissement de seuil dû pour une mission, relu dans son état enregistré (jamais perdu par une course)."""
        if mission is None:
            return None
        alert = self.limits_for(mission["user_id"])[0]
        cost = mission["cost_usd"]
        if not alert or (mission["checkin"] != "alerte" and (cost is None or cost < alert)):
            return None
        return costguard.alert_text(cost if cost is not None else alert, alert, self.max_mission_usd)

    def close_run(self, mission, state: str, output: str, cost: float | None, source: str | None,
                  hermes: HermesClient) -> str | None:
        """Clôture la mission d'une exécution terminée. Renvoie l'avertissement de seuil à afficher, s'il y a lieu.

        Une seule clôture l'emporte (`finish_mission` est conditionnel) et journalise. Une clôture perdante
        relit la mission : elle renvoie quand même l'avertissement dû, pour que la réponse enregistrée ne le perde pas.
        """
        if mission is None:
            return None
        current = self.store.mission(mission["id"])
        if current is None:
            return None
        if current["status"] != "en_cours":
            return self.alert_notice(current)
        if cost is None:
            cost = self.session_cost(hermes, current)
            source = "estimé" if cost is not None else None
        final = "terminee" if state == "completed" else ("arretee" if state == "cancelled" else "echouee")
        reason = None
        alert = self.limits_for(current["user_id"])[0]
        limit, which = self.hard_limit(current)
        if cost is not None and limit is not None and cost > limit:
            reason = which
        if cost is not None and alert and cost >= alert and current["checkin"] is None:
            if self.store.mission_flag(current["id"], None, "alerte"):
                self.store.audit(current["user_id"], "mission_seuil_franchi",
                                 f"mission {current['id']} {cost:.4f} USD >= {alert:.4f}")
        if self.store.finish_mission(current["id"], final, output, cost, reason, source):
            if reason is not None:
                self.store.audit(current["user_id"], "mission_plafond_depasse",
                                 f"mission {current['id']} coût {cost:.4f} USD")
            self.store.audit(current["user_id"], "mission_fin", f"{current['id']} {final}")
        return self.alert_notice(self.store.mission(current["id"]) or current)

    def usage_status(self, hermes: HermesClient, run_id: str) -> tuple[str, dict, str, float | None, str | None]:
        status = hermes.run_status(run_id)
        usage = status.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        cost, source = costguard.run_cost(usage, *self.tarifs())
        return str(status.get("status") or ""), usage, str(status.get("output") or ""), cost, source

    def engagement_estimate(self, engagement) -> dict:
        """Coût mensuel estimé d'une tâche planifiée : moyenne des derniers passages × fréquence."""
        costs = self.store.series_costs(engagement["series_id"] or engagement["id"])
        soon = engagement["status"] == "planifie" and engagement["due_at"] - self.now() <= 30 * 86400
        estimate = costguard.monthly_estimate(costs, engagement["repeat_days"], soon)
        if estimate is None:
            return {"disponible": False, "texte": "estimation indisponible"}
        return {"disponible": True, "source": "moyenne des derniers passages (coût estimé)", **estimate}

    # --- messages en attente ----------------------------------------------
    def receipt_for(self, mission) -> dict | None:
        """Reçu d'une mission clôturée, calculé depuis les tables existantes."""
        if mission is None or mission["status"] == "en_cours":
            return None
        drafts = self.store.drafts_between(mission["user_id"], mission["created_at"], mission["ended_at"])
        return build_receipt(mission, self.store.mission_tools(mission["id"]), drafts, self.max_mission_usd)

    # --- tours : démarrage commun, plafonds, file d'attente -----------------
    QUEUE_MAX = 5

    def cap_refusal(self, user) -> str | None:
        """Plafonds jour (24 h glissantes) et mois du compte : texte du refus, ou None. Journalise le refus."""
        if self.max_day_usd:
            spent = self.store.cost_since(self.now() - 86400)
            if spent >= self.max_day_usd:
                self.store.audit(user["id"], "chat_refusé_plafond", f"{spent:.4f} USD")
                return "plafond de dépense journalier atteint : aucune nouvelle mission n'est lancée"
        month_cap = self.limits_for(user["id"])[1]
        if month_cap:
            month_spent = self.month_spent(user["id"])
            if month_spent >= month_cap:
                self.store.audit(user["id"], "chat_refusé_plafond_mensuel", f"{month_spent:.4f} USD")
                return "plafond de dépense mensuel du compte atteint : aucune nouvelle mission n'est lancée"
        return None

    def start_turn(self, user, conv, text: str, hermes: HermesClient, instructions: str | None = None):
        """Message utilisateur + réponse en attente + exécution + mission. À appeler sous chat_lock.

        Renvoie (answer_id, run_id, mission_id) ; lève HermesError (réponse marquée en échec) si le moteur refuse."""
        session_id = conv["hermes_session_id"]
        self.store.add_message(conv["id"], "user", text, created_at=self.now())
        answer_id = self.store.add_message(conv["id"], "assistant", "", status="pending", created_at=self.now())
        base = hermes.session_counters(session_id)
        try:
            run_id = hermes.start_run(text, session_id, f"arpagona-{session_id}-msg-{answer_id}",
                                      instructions=instructions)
        except HermesError as exc:
            self.store.settle_message(answer_id, "Le moteur est indisponible.", "failed")
            self.store.audit(user["id"], "chat_échec", str(exc))
            raise
        self.store.set_run_id(answer_id, run_id)
        tok_in0, tok_out0 = (base["input"], base["output"]) if base else (None, None)
        mission_id = self.store.start_mission(user["id"], conv["id"], run_id, text, tok_in0, tok_out0)
        return answer_id, run_id, mission_id

    def follow_run(self, user_id: int, mission_id: int, answer_id: int, run_id: str, hermes: HermesClient) -> None:
        """Suivi d'un tour lancé sans navigateur connecté (file d'attente) : outils du reçu, puis règlement."""
        try:
            for event in hermes.events(run_id):
                if event.get("event") == "tool.started":
                    name = tool_name(event.get("tool", ""))
                    if name:
                        self.store.record_mission_tool(user_id, mission_id, name)
        except HermesError:
            pass
        except Exception:
            pass
        for _ in range(30):
            result = self.settle_from_engine(answer_id, run_id, hermes)
            if result is not None and result["status"] in TERMINAL:
                return
            time.sleep(1)

    def drain_queue(self, conversation_id: int) -> None:
        """Lance le plus ancien message en file si aucune réponse n'est en cours. Les plafonds sont revérifiés."""
        with self.chat_lock:
            if self.store.has_pending(conversation_id):
                return
            row = self.store.claim_queued(conversation_id)
            if row is None:
                return
            user = self.store.user_by_id(row["user_id"])
            conv = self.store.conversation_by_id(conversation_id, row["user_id"]) if user else None
            hermes = self.hermes_for(user["login"]) if user else None
            reason = None
            if user is None or conv is None or hermes is None:
                reason = "aucun agent disponible pour ce compte"
            else:
                reason = self.cap_refusal(user)
            if reason is None:
                try:
                    answer_id, run_id, mission_id = self.start_turn(user, conv, row["content"], hermes,
                                                                    self.tasks.instructions(user))
                except HermesError:
                    reason = "le moteur est indisponible"
                else:
                    self.store.audit(user["id"], "chat_file_lancé", f"mission {mission_id}")
            if reason is not None:
                if conv is not None:
                    self.store.add_message(conv["id"], "user", row["content"], created_at=self.now())
                    self.store.add_message(conv["id"], "assistant", "Message en file non lancé : " + reason + ".",
                                           status="failed", created_at=self.now())
                if user is not None:
                    self.store.audit(user["id"], "chat_file_refusé", reason[:120])
                started = False
            else:
                started = True
        if started:
            self.start_watch(mission_id, hermes)
            threading.Thread(target=self.follow_run, args=(user["id"], mission_id, answer_id, run_id, hermes),
                             name=f"suivi-{mission_id}", daemon=True).start()
        else:
            self.drain_queue(conversation_id)  # le message suivant, s'il y en a un

    def settle_from_engine(self, message_id: int, run_id: str | None, hermes: HermesClient | None = None) -> dict | None:
        """Arrête l'état d'une réponse d'après le moteur. Ne conclut rien si l'exécution est encore en cours.

        Renvoie None si l'état est inconnu (moteur injoignable), sinon
        ``{"status", "output", "cost"}``. La mission liée à l'exécution est clôturée ici :
        un seul point de vérité, jamais le flux relayé.
        """
        if not run_id:
            self.store.settle_message(message_id, "La demande n'a pas pu être transmise.", "failed")
            return {"status": "failed", "output": "", "cost": None}
        engine = hermes or self.hermes
        try:
            state, usage, output, cost, source = self.usage_status(engine, run_id)
        except HermesError:
            return None
        mission = self.store.mission_for_run(run_id)
        notice = None
        if state in TERMINAL:
            notice = self.close_run(mission, state, output, cost, source, engine)
        suffix = f"\n\n{notice}" if notice else ""
        if state == "completed":
            self.store.settle_message(message_id, output + suffix, "done")
        elif state in TERMINAL:
            self.store.settle_message(message_id, "La réponse n'a pas abouti." + suffix, "failed")
        else:
            return {"status": state, "output": "", "cost": cost}
        row = self.store.message_by_id(message_id)
        if row is not None:
            self.drain_queue(row["conversation_id"])
        return {"status": state, "output": output, "cost": cost}


def _float_or_none(value):
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "ARPAGONA"
        sys_version = ""
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # journal applicatif dans la table audit, pas sur stderr
            return

        # --- utilitaires ---------------------------------------------------
        def _headers(self, status: int, ctype: str, length: int | None, extra: dict | None = None,
                     frame_self: bool = False) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            if length is not None:
                self.send_header("Content-Length", str(length))
            self.send_header("X-Content-Type-Options", "nosniff")
            # Seul l'écran d'un module peut s'afficher dans un cadre, et seulement dans Agent Core lui-même.
            self.send_header("X-Frame-Options", "SAMEORIGIN" if frame_self else "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; frame-ancestors " + ("'self'" if frame_self else "'none'")
                             + "; base-uri 'none'; form-action 'self'")
            self.send_header("Cache-Control", "no-store")
            # Une connexion par requête : un corps non lu (requête refusée) ne peut pas être pris pour la suivante.
            self.send_header("Connection", "close")
            self.close_connection = True
            for name, value in (extra or {}).items():
                for item in (value if isinstance(value, list) else [value]):
                    self.send_header(name, item)
            self.end_headers()

        def _json(self, status: int, payload: dict, extra: dict | None = None) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._headers(status, "application/json; charset=utf-8", len(body), extra)
            self.wfile.write(body)

        def _token(self) -> str | None:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            return cookie[COOKIE].value if COOKIE in cookie else None

        def _user(self):
            token = self._token()
            user = app.store.user_for_token(token) if token else None
            if user is None:
                login = self._access_login()
                if login:
                    user = app.store.user_by_login(login)
            return user

        def _access_login(self) -> str | None:
            """Compte du banc correspondant à l'identité Cloudflare Access vérifiée par nginx.

            nginx valide le JWT Access (auth_request), puis transmet X-Auth-User et le secret
            partagé X-Arpagona-Access. Sans ce secret exact, l'en-tête X-Auth-User est ignoré.
            Seules les adresses listées dans ARPAGONA_ACCESS_LOGINS ouvrent un compte."""
            if not app.access_secret:
                return None
            given = self.headers.get("X-Arpagona-Access", "")
            if not given or not hmac.compare_digest(given, app.access_secret):
                return None
            email = self.headers.get("X-Auth-User", "").strip().lower()
            return app.access_logins.get(email) if email else None

        def _body(self, require_marker: bool = True) -> dict | None:
            """Corps JSON. L'en-tête X-Arpagona interdit les envois inter-sites simples côté navigateur ;
            les appels internes (outils du plugin) en sont dispensés mais exigent le jeton de service."""
            if require_marker and self.headers.get("X-Arpagona") != "1":
                return None
            if "application/json" not in self.headers.get("Content-Type", ""):
                return None
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return None
            if not 0 < length <= MAX_BODY:
                return None
            try:
                data = json.loads(self.rfile.read(length))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return None
            return data if isinstance(data, dict) else None

        def _cookie(self, value: str, max_age: int, name: str = COOKIE) -> str:
            parts = [f"{name}={value}", "Path=/", "HttpOnly", "SameSite=Strict", f"Max-Age={max_age}"]
            if app.cookie_secure:
                parts.append("Secure")
            return "; ".join(parts)

        def _bridge_cookie(self, login: str) -> str | None:
            """Cookie pont pour les comptes autorisés uniquement (jamais `mael`)."""
            if not app.bridge_key or login not in app.bridge_logins:
                return None
            token = bridge_token.issue(app.bridge_key, login, SESSION_TTL_S)
            return self._cookie(token, SESSION_TTL_S, bridge_token.COOKIE)

        # --- routage -------------------------------------------------------
        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/api/health":
                return self._json(200, {"status": "ok", "ui": ui_version(app.static_dir)})
            if path == "/api/me":
                user = self._user()
                if not user:
                    return self._json(401, {"error": "non connecté"})
                me = {"login": user["login"], "name": user["display_name"],
                      "role": user["role"], "admin": user["role"] == "admin",
                      "mail": app.mailer is not None,
                      "memoire": app.memoire is not None and app.memoire.member(user["login"]),
                      "team": app.team_logins() if user["login"] in app.team_logins() else [],
                      "perso": app.perso.modules(user["login"]) if app.perso else []}
                if app.demo is not None and user["login"] in app.demo_logins:
                    me["demo_laura"] = True  # bouton « Mode démo Laura » : jamais pour les autres comptes
                if app.demo_pme is not None:
                    me["demo_pme"] = True    # instance démo dédiée : PME industrielle fictive
                if app.bridge_key and user["login"] in app.bridge_logins:
                    me["gona"] = True  # bouton de bascule vers GONA : jamais pour les autres comptes
                return self._json(200, me)
            if path.startswith("/api/kanban/"):
                return self._kanban(path, False)
            if path.startswith("/api/demo/laura/"):
                return self._demo("GET")
            if path.startswith("/api/demo/pme/"):
                return self._demo_pme("GET")
            if self._is_perso(path):
                return self._perso("GET")
            if path == "/api/conversation":
                return self._conversation()
            if path == "/api/missions":
                return self._missions()
            if path == "/api/missions/receipt":
                return self._mission_receipt()
            if path == "/api/tasks":
                return self._tasks_list()
            if path == "/api/tasks/show":
                return self._task_show()
            if path == "/api/comptes-rendus":
                return self._comptes_rendus()
            if path == "/api/couts":
                return self._couts_get()
            if path == "/api/audit":
                return self._audit()
            if path == "/api/export":
                return self._export()
            if path == "/api/memoire":
                return self._memoire_list()
            if path == "/api/memoire/source":
                return self._memoire_source()
            if path == "/api/engagements":
                return self._engagements()
            if path == "/api/drafts":
                return self._drafts()
            if path == "/api/devis":
                return self._devis_list()
            if path == "/internal/engagements":
                return self._internal_engagements()
            if path == "/internal/tasks":
                return self._internal_task_list()
            if path.startswith("/internal/compta/"):
                return self._internal_compta("GET")
            if path == "/api/media":
                return self._media()
            if path == "/api/modules":
                return self._modules_list()
            if path.startswith("/api/modules/"):
                return self._module_relay("GET")
            if path.startswith("/modules/"):
                return self._module_file(path)
            if path.startswith("/api/"):
                return self._json(404, {"error": "inconnu"})
            return self._static(path)

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if path.startswith("/api/modules/"):
                return self._module_relay("POST")
            if path == "/api/login":
                return self._login()
            if path == "/api/logout":
                return self._logout()
            if path.startswith("/api/kanban/"):
                return self._kanban(path, True)
            if path.startswith("/api/demo/laura/"):
                return self._demo("POST")
            if path.startswith("/api/demo/pme/"):
                return self._demo_pme("POST")
            if self._is_perso(path):
                return self._perso("POST")
            if path == "/api/chat":
                return self._chat()
            if path == "/api/missions/stop":
                return self._mission_stop()
            if path == "/api/tasks/reply":
                return self._task_reply()
            if path == "/api/tasks/stop":
                return self._task_stop()
            if path == "/api/couts":
                return self._couts_set()
            if path in ("/api/memoire/corriger", "/api/memoire/oublier"):
                return self._memoire_write(path.rsplit("/", 1)[1])
            if path == "/api/drafts/decide":
                return self._decide()
            if path == "/api/drafts/send":
                return self._draft_send()
            if path == "/api/devis":
                return self._devis_add()
            if path == "/api/devis/confirmer":
                return self._devis_confirm()
            if path == "/api/devis/reponse":
                return self._devis_reply()
            if path == "/api/relances/preparer":
                return self._relance_prepare()
            if path == "/api/relances/reporter":
                return self._relance_snooze()
            if path == "/internal/devis":
                return self._internal_devis()
            if path == "/internal/devis/reponses":
                return self._internal_replies()
            if path == "/internal/engagements":
                return self._internal_record()
            if path == "/internal/drafts":
                return self._internal_draft()
            if path == "/internal/tasks":
                return self._internal_task_launch()
            if path.startswith("/internal/compta/"):
                return self._internal_compta("POST")
            if path == "/internal/tasks/question":
                return self._internal_task_question()
            if path == "/internal/tasks/progress":
                return self._internal_task_progress()
            if path == "/internal/tasks/reply":
                return self._internal_task_reply()
            return self._json(404, {"error": "inconnu"})

        @staticmethod
        def _card(result):
            return result.get("task", result) if isinstance(result, dict) else {}

        def _kanban(self, path, mutation):
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            op = path.removeprefix("/api/kanban/")
            from urllib.parse import parse_qs, urlsplit
            query = parse_qs(urlsplit(self.path).query)
            if mutation:
                data = self._body()
                allowed = {"create", "assign", "comment", "complete", "block", "unblock", "archive"}
            else:
                allowed = {"list", "show"}
                data = {"id": query["id"][0]} if "id" in query else {}
            if op not in allowed or data is None:
                return self._json(400, {"error": "opération invalide"})
            client = app.kanban_for(user["login"])
            if client is None:
                return self._json(503, {"error": "Kanban indisponible"})
            login = user["login"]
            team = app.team_logins()
            data.pop("author", None)
            data.pop("created_by", None)
            if op == "comment":
                # L'auteur vient du compte connecté, jamais du navigateur. Commenter reste ouvert à toute l'équipe.
                data["author"] = user["display_name"]
            if not team:
                data.pop("assignee", None)  # poste de développement sans équipe : aucune affectation par le navigateur
            if team and op in ("create", "assign"):
                chosen = data.get("assignee") or (login if op == "create" else "")
                if chosen not in team:
                    return self._json(400, {"error": "responsable inconnu : choisir un compte de l'équipe"})
                data["assignee"] = chosen
                if op == "create":
                    data["created_by"] = login
            if team and op in ("complete", "block", "unblock", "archive", "assign"):
                # Visibilité commune ≠ droit de décider : seul le responsable de la carte agit dessus.
                # Une carte sans responsable ne se décide pas : on la rattache d'abord (assign) à un responsable.
                status, shown = client.call("show", {"id": data.get("id", "")})
                if status != 200:
                    return self._json(status, shown)
                owner = self._card(shown).get("assignee")
                if not owner and op != "assign":
                    return self._json(403, {"error": "carte sans responsable : affectez-la d'abord à un responsable"})
                if owner and owner != login:
                    app.store.audit(user["id"], "kanban_refusé_" + op, str(data.get("id", ""))[:64])
                    return self._json(403, {"error": f"seul le responsable de la carte ({owner}) peut le faire"})
            status, result = client.call(op, data)
            if team and status == 200 and op in ("list", "show"):
                scope = query.get("scope", ["all"])[0]
                if op == "list" and isinstance(result, list):
                    for card in result:
                        card["mine"] = card.get("assignee") == login
                    if scope == "mine":
                        result = [c for c in result if c["mine"]]
                elif op == "show":
                    card = self._card(result)
                    card["mine"] = card.get("assignee") == login
                    card["can_decide"] = card.get("assignee") == login
            app.store.audit(user["id"], "kanban_" + op, str(status) + " " + str(data.get("id", ""))[:64])
            return self._json(status, result)

        # --- « Ce que l'agent retient » --------------------------------------
        def _memoire_user(self):
            user = self._user()
            if not user:
                self._json(401, {"error": "non connecté"})
                return None
            if app.memoire is None:
                self._json(503, {"error": "mémoire non branchée sur cette instance"})
                return None
            return user

        def _memoire_fail(self, user, action: str, zone: str, memory_id: str, exc: MemoireError):
            # Journal : zone, identifiant court, issue. Jamais le contenu d'un souvenir.
            app.store.audit(user["id"], f"memoire_{action}_refus" if exc.status in (400, 403, 404, 409, 422) else
                            f"memoire_{action}_echec", f"{zone} {str(memory_id)[:8]} {exc.status}")
            return self._json(exc.status, {"error": exc.message})

        def _memoire_list(self):
            user = self._memoire_user()
            if not user:
                return
            query = parse_qs(urlsplit(self.path).query)
            zone = query.get("zone", ["tout"])[0]
            try:
                data = app.memoire.list_facts(user["login"], user["role"] == "admin", zone, query.get("q", [""])[0])
            except MemoireError as exc:
                return self._memoire_fail(user, "lire", zone, "-", exc)
            app.store.audit(user["id"], "memoire_lire", f"{zone} {len(data['faits'])}")
            return self._json(200, data)

        def _memoire_source(self):
            user = self._memoire_user()
            if not user:
                return
            memory_id = parse_qs(urlsplit(self.path).query).get("id", [""])[0]
            try:
                data = app.memoire.source_excerpt(user["login"], memory_id)
            except MemoireError as exc:
                return self._memoire_fail(user, "source", "perso", memory_id, exc)
            app.store.audit(user["id"], "memoire_source", f"perso {memory_id[:8]}")
            return self._json(200, data)

        def _memoire_write(self, op: str):
            user = self._memoire_user()
            if not user:
                return
            data = self._body()
            if data is None:
                return self._json(400, {"error": "requête invalide"})
            zone, memory_id = str(data.get("zone", "")), str(data.get("id", ""))
            admin = user["role"] == "admin"
            try:
                if op == "corriger":
                    result = app.memoire.correct(user["login"], admin, zone, memory_id, str(data.get("empreinte", "")),
                                                 str(data.get("texte", "")), data.get("confirme"))
                else:
                    result = app.memoire.forget(user["login"], admin, zone, memory_id, str(data.get("empreinte", "")),
                                                data.get("confirme"), data.get("purger_source") is True)
            except MemoireError as exc:
                return self._memoire_fail(user, op, zone, memory_id, exc)
            proof = result["verification"]
            app.store.audit(user["id"], f"memoire_{op}", f"{zone} {memory_id[:8]} verifie={proof['verifie']}"
                            + (f" source_supprimee={proof.get('source_supprimee')}" if op == "oublier" else ""))
            return self._json(200, result)

        # --- prise à modules (docs/MODULES.md) -------------------------------
        def _modules_list(self) -> None:
            if not self._user():
                return self._json(401, {"error": "non connecté"})
            return self._json(200, {"modules": modules_lib.load(app.modules_dir)})

        def _module_relay(self, method: str) -> None:
            """Relais /api/modules/<id>/<chemin> -> service local du module (docs/MODULES.md, « Relais »)."""
            import urllib.error
            import urllib.request
            rest = self.path.removeprefix("/api/modules/")
            mid, _, sub = rest.partition("/")
            svc = modules_lib.service_of(app.modules_dir, mid)
            if svc is None or not modules_lib.relay_path_ok(sub):
                return self._json(404, {"error": "inconnu"})
            public = any(sub.startswith(p) for p in svc["public"])
            user = None if public else self._user()
            if not public and not user:
                return self._json(401, {"error": "non connecté"})
            if not public and method != "GET" and self.headers.get("X-Arpagona") != "1":
                return self._json(403, {"error": "en-tête X-Arpagona manquant"})
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
            except ValueError:
                return self._json(400, {"error": "requête invalide"})
            if length < 0 or length > svc["taille_max"]:
                return self._json(413, {"error": "trop gros"})
            body = self.rfile.read(length) if length else None
            headers = {"Content-Type": self.headers.get("Content-Type", "application/octet-stream")}
            for h in ("Authorization", "X-Ductia-Bras", "X-Empreinte", "X-Nom-Fichier"):
                if public and self.headers.get(h):
                    headers[h] = self.headers.get(h)
            if app.module_key:
                headers["X-Arpagona-Module-Key"] = app.module_key
            if user:
                headers["X-Arpagona-Login"] = user["login"]
                headers["X-Arpagona-Nom"] = urllib.request.quote(user["display_name"] or user["login"])
                headers["X-Arpagona-Role"] = user["role"]
            req = urllib.request.Request(svc["url"] + "/" + sub, data=body, method=method, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    status, data, ctype = resp.status, resp.read(), resp.headers.get("Content-Type", "application/json")
                    rendus = {h: resp.headers.get(h) for h in ("X-Empreinte", "X-Nom-Fichier") if resp.headers.get(h)}
            except urllib.error.HTTPError as exc:
                status, data, ctype = exc.code, exc.read(), exc.headers.get("Content-Type", "application/json")
                rendus = {}
            except (urllib.error.URLError, OSError, TimeoutError):
                return self._json(503, {"error": f"module {mid} indisponible"})
            if user and method != "GET" and status < 400:
                app.store.audit(user["id"], f"module:{mid}", sub.split("?", 1)[0][:200])
            # l'empreinte et le nom d'un fichier rendu par le module passent tels quels (le bras les vérifie)
            self._headers(status, ctype, len(data), rendus or None)
            self.wfile.write(data)

        def _module_file(self, path: str) -> None:
            if not self._user():
                return self._json(401, {"error": "non connecté"})
            _, _, rest = path.partition("/modules/")
            mid, _, name = rest.partition("/")
            folder = modules_lib.active_folder(app.modules_dir, mid)
            found = modules_lib.read_file(folder, name) if folder and name else None
            if found is None:
                return self._json(404, {"error": "inconnu"})
            body, suffix = found
            self._headers(200, modules_lib.FILE_TYPES[suffix], len(body), frame_self=True)
            self.wfile.write(body)

        # --- modules personnels par compte (Compta, PDCA, Stratégie) ---------------------
        @staticmethod
        def _is_perso(path: str) -> bool:
            return path.split("/")[1:3] in (["api", "compta"], ["api", "pdca"], ["api", "pilotage"])

        def _perso(self, method: str) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            url = urlsplit(self.path)
            segments = [s for s in url.path.split("/") if s]
            module, parts = segments[1], segments[2:]
            # Compte non autorisé : 404 avant toute lecture du corps, comme une route qui n'existe pas.
            if app.perso is None or not app.perso.allowed(user["login"], module):
                return self._json(404, {"error": "inconnu"})
            body = None
            if method == "POST":
                body = self._body()
                if body is None:
                    return self._json(400, {"error": "requête invalide"})
            reply = app.perso.handle(user["login"], module, method, parts, parse_qs(url.query), body)
            if method == "POST":
                app.store.audit(user["id"], f"perso_{module}_{'_'.join(parts)}"[:60], str(reply.status))
            if isinstance(reply.payload, (bytes, bytearray)):
                self._headers(reply.status, reply.ctype or "application/octet-stream", len(reply.payload), reply.headers)
                self.wfile.write(reply.payload)
                return
            return self._json(reply.status, reply.payload)

        # --- mode démo Laura : données fictives, aucun envoi, aucune lecture des données réelles ---------
        def _demo(self, method: str) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            # Compte non autorisé (ou démo non configurée) : 404 avant toute lecture du corps, comme une route absente.
            if app.demo is None or user["login"] not in app.demo_logins:
                return self._json(404, {"error": "inconnu"})
            action = urlsplit(self.path).path[len("/api/demo/laura/"):].strip("/")
            body = {}
            if method == "POST":
                body = self._body()
                if body is None:
                    return self._json(400, {"error": "requête invalide"})
            try:
                if method == "GET" and action == "etat":
                    return self._json(200, app.demo.etat())
                if method == "GET" and action.startswith("section/"):
                    return self._json(200, app.demo.section(action.split("/", 1)[1]))
                if method == "POST" and action == "entrer":
                    etat = app.demo.activer()
                    app.store.audit(user["id"], "demo_laura_entree", "mode démo (données fictives)")
                    return self._json(200, etat)
                if method == "POST" and action == "quitter":
                    etat = app.demo.quitter()
                    app.store.audit(user["id"], "demo_laura_sortie", "mode démo quitté, données purgées")
                    return self._json(200, etat)
                if method == "POST" and action == "chat":
                    text = body.get("text")
                    if not isinstance(text, str) or not text.strip() or len(text) > 2000:
                        return self._json(400, {"error": "question invalide"})
                    return self._json(200, app.demo.repondre(text))
                if method == "POST" and action == "exception":
                    return self._json(200, app.demo.traiter_exception(str(body.get("ref", ""))[:60]))
                if method == "POST" and action == "brouillon":
                    return self._json(200, app.demo.approuver_brouillon(str(body.get("ref", ""))[:60]))
            except DemoInactive:
                return self._json(409, {"error": "La démo n'est pas active.", "actif": False})
            except (KeyError, ValueError):
                return self._json(404, {"error": "inconnu"})
            return self._json(404, {"error": "inconnu"})

        # --- PME industrielle fictive : instance dédiée uniquement, aucun effet réel ---------------
        def _demo_pme(self, method: str) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            pme = app.demo_pme
            if pme is None:   # route absente de toute autre instance : un vrais compte n'a rien ici
                return self._json(404, {"error": "inconnu"})
            action = urlsplit(self.path).path[len("/api/demo/pme/"):].strip("/")
            body = {}
            if method == "POST":
                body = self._body()
                if body is None:
                    return self._json(400, {"error": "requête invalide"})
            try:
                if method == "GET":
                    if action == "etat":
                        return self._json(200, pme.etat())
                    if action == "sante":
                        return self._json(200, {"ok": True, "moteur": app.hermes.healthy() if app.hermes else False,
                                                "agent_auto": app.demo_pme_agent_auto})
                    if action.startswith("section/"):
                        return self._json(200, pme.section(action.split("/", 1)[1]))
                if method == "POST":
                    if action == "avancer":
                        jours = body.get("jours", 1)
                        etat = pme.avancer(jours, "accelere")
                        app.store.audit(user["id"], "demo_pme_avancer", f"accelere {jours} j")
                        return self._json(200, etat)
                    if action == "evenement":
                        type_ = str(body.get("type", ""))
                        r = pme.evenement(type_)
                        app.store.audit(user["id"], "demo_pme_evenement", type_[:40])
                        return self._json(200, r)
                    if action == "validation":
                        r = pme.valider(body.get("id"), str(body.get("decision", "")), par=user["login"],
                                        note=str(body.get("note", ""))[:200])
                        app.store.audit(user["id"], "demo_pme_validation", f"{body.get('id')} {body.get('decision')}"[:60])
                        return self._json(200, r)
                    if action == "instantane":
                        return self._json(200, pme.instantane(str(body.get("nom", ""))))
                    if action == "rejouer":
                        return self._json(200, pme.rejouer(str(body.get("nom", "")), body.get("jours", 3)))
                    if action == "agent/executer":
                        r = pme.agent_executer(app.hermes, body.get("id"))
                        return self._json(200, r)
            except DemoPmeErreur as exc:
                return self._json(400, {"error": str(exc)})
            except (KeyError, ValueError, TypeError):
                return self._json(404, {"error": "inconnu"})
            return self._json(404, {"error": "inconnu"})

        # --- images du fil (MEDIA:/chemin.png), PAR COMPTE -------------------------
        def _media(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            raw = parse_qs(urlsplit(self.path).query).get("path", [""])[0]
            profile = app.agents.for_login(user["login"]) if app.agents is not None else None
            found = media.read(profile.media_root, raw) if profile and profile.media_root else None
            if found is None:
                return self._json(404, {"error": "inconnu"})
            body, ctype = found
            self._headers(200, ctype, len(body), {"Content-Disposition": "inline"})
            self.wfile.write(body)

        # --- fichiers statiques ---------------------------------------------
        def _static(self, path: str) -> None:
            name = "index.html" if path in ("/", "") else path.lstrip("/")
            target = (app.static_dir / name).resolve()
            if (app.static_dir not in target.parents or not target.is_file()
                    or target.suffix not in STATIC_TYPES):
                return self._json(404, {"error": "inconnu"})
            body = target.read_bytes()
            self._headers(200, STATIC_TYPES[target.suffix], len(body))
            self.wfile.write(body)

        # --- session ---------------------------------------------------------
        def _login(self) -> None:
            data = self._body()
            if not data:
                return self._json(400, {"error": "requête invalide"})
            login, password = str(data.get("login", ""))[:64], str(data.get("password", ""))[:256]
            if app.login_locked(login):
                app.store.audit(None, "connexion_bloquée", login)
                return self._json(429, {"error": "trop d'essais, réessayez dans une minute"})
            user = app.store.check_password(login, password)
            if not user:
                app.login_failed(login)
                app.store.audit(None, "connexion_refusée", login)
                return self._json(401, {"error": "identifiants incorrects"})
            app.login_ok(login)
            token = app.store.open_session(user["id"])
            app.store.audit(user["id"], "connexion")
            cookies = [self._cookie(token, SESSION_TTL_S)]
            bridge = self._bridge_cookie(user["login"])
            if bridge:
                cookies.append(bridge)
            self._json(200, {"login": user["login"], "name": user["display_name"]},
                       {"Set-Cookie": cookies})

        def _logout(self) -> None:
            if self._body() is None and self.headers.get("X-Arpagona") != "1":
                return self._json(400, {"error": "requête invalide"})
            token = self._token()
            user = self._user()
            if token:
                app.store.close_session(token)
            if user:
                app.store.audit(user["id"], "déconnexion")
            self._json(200, {"status": "ok"},
                       {"Set-Cookie": [self._cookie("", 0), self._cookie("", 0, bridge_token.COOKIE)]})

        # --- conversation ----------------------------------------------------
        def _conversation(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            app.tasks.refresh(user)
            with app.chat_lock:
                conv = app.store.conversation_for(user["id"])
                hermes = app.hermes_for(user["login"])
                for row in app.store.messages(conv["id"]):
                    if row["status"] == "pending" and hermes is not None:
                        app.settle_from_engine(row["id"], row["run_id"], hermes)
                rows = app.store.visible_messages(conv)
                queued = app.store.queued_messages(conv["id"])
            self._json(200, {"queued": [{"id": q["id"], "text": q["content"], "at": q["created_at"]} for q in queued],
                             **app.tasks.listing(user),
                             "messages": [
                {"id": r["id"], "role": r["role"], "text": r["content"], "status": r["status"], "at": r["created_at"], "conversation": r["conversation_id"],
                 "task": r["task_id"],
                 "receipt": (app.receipt_for(app.store.mission_for_run(r["run_id"]))
                             if r["role"] == "assistant" and r["run_id"] and r["status"] != "pending" else None)}
                for r in rows]})

        def _busy(self, user, conv, pending, text: str, hermes) -> None:
            """Message écrit pendant un tour : injecté dans l'exécution en cours (steer), sinon mis en file.

            Appelé sous chat_lock. Jamais de 409 : le composeur n'est pas bloqué."""
            conv_id = conv["id"]
            run_id = pending["run_id"] if pending is not None else None
            if run_id and not app.store.queued_messages(conv_id) and hermes.steer(run_id, text):
                app.store.add_message(conv_id, "user", text, created_at=app.now())
                app.store.audit(user["id"], "chat_steer", f"run {run_id}")
                return self._json(200, {"state": "steered", "run": run_id})
            if len(app.store.queued_messages(conv_id)) >= app.QUEUE_MAX:
                return self._json(429, {"error": "trop de messages en attente : patientez la fin de la réponse"})
            app.store.queue_message(conv_id, user["id"], text, app.now())
            app.store.audit(user["id"], "chat_file", f"run {run_id}")
            self._json(200, {"state": "queued"})
            if pending is not None:  # le tour est peut-être déjà fini : le règlement lance la file
                threading.Thread(target=app.settle_from_engine, args=(pending["id"], run_id, hermes),
                                 daemon=True).start()
            else:
                threading.Thread(target=app.drain_queue, args=(conv_id,), daemon=True).start()

        def _chat(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            data = self._body()
            text = str(data.get("text", "")).strip() if data else ""
            if not text or len(text) > MAX_TEXT:
                return self._json(400, {"error": "message vide ou trop long"})
            conv = app.store.conversation_for(user["id"])
            if text.startswith("/"):
                with app.chat_lock:
                    conv = app.store.conversation_for(user["id"])
                    if app.store.has_pending(conv["id"]) or app.store.queued_messages(conv["id"]):
                        return self._json(409, {"error": "une réponse est déjà en cours"})
                    return self._command(user, conv, text)
            hermes = app.hermes_for(user["login"])
            if hermes is None:
                app.store.audit(user["id"], "chat_refusé_sans_agent", user["login"])
                return self._json(503, {"error": "aucun agent personnel n'est configuré pour ce compte"})
            # Plafonds jour et mois : refus avant tout appel facturé, y compris pour un message injecté ou mis en file.
            refusal = app.cap_refusal(user)
            if refusal:
                return self._json(429, {"error": refusal})
            with app.chat_lock:
                conv = app.store.conversation_for(user["id"])
                pending = app.store.pending_message(conv["id"])
                if pending is not None or app.store.queued_messages(conv["id"]):
                    return self._busy(user, conv, pending, text, hermes)
                reason = app.rotation_reason(conv)
                if reason:
                    old_id = conv["id"]
                    conv = app.store.new_conversation(user["id"], reason, app.now())
                    app.store.audit(user["id"], "rotation_session", f"{reason} {old_id} -> {conv['id']}")
                instructions = "\n\n".join(x for x in (app.handoff(conv), app.tasks.instructions(user)) if x) or None
                try:
                    answer_id, run_id, mission_id = app.start_turn(user, conv, text, hermes, instructions)
                except HermesError:
                    return self._json(502, {"error": "moteur indisponible"})
            app.start_watch(mission_id, hermes)
            app.store.audit(user["id"], "chat", f"message {answer_id} mission {mission_id}")

            self._headers(200, "text/event-stream; charset=utf-8", None,
                          {"X-Accel-Buffering": "no"})
            client_alive = True

            def send(payload: dict) -> None:
                nonlocal client_alive
                if not client_alive:
                    return
                try:
                    self.wfile.write(b"data: " + json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n\n")
                    self.wfile.flush()
                except OSError:
                    client_alive = False  # le navigateur est parti : on continue de suivre l'exécution

            send({"type": "start", "id": answer_id, "mission": mission_id})
            try:
                for event in hermes.events(run_id):
                    kind = event.get("event", "")
                    if kind == "message.delta":
                        send({"type": "delta", "text": event.get("delta", "")})
                    elif kind in ("tool.started", "tool.completed"):
                        send({"type": "tool", "name": str(event.get("tool", "")), "state": kind.split(".")[1]})
                        if kind == "tool.started":
                            name = tool_name(event.get("tool", ""))
                            if name:
                                app.store.record_mission_tool(user["id"], mission_id, name)
            except HermesError:
                pass
            # L'état final vient toujours du moteur, pas du flux relayé.
            deadline = time.time() + 30
            while time.time() < deadline:
                app.settle_from_engine(answer_id, run_id, hermes)
                current = app.store.message_by_id(answer_id)
                if current is None or current["status"] != "pending":
                    break
                time.sleep(1)
            final = next((r for r in app.store.messages(conv["id"]) if r["id"] == answer_id), None)
            send({"type": "end", "id": answer_id, "status": final["status"] if final else "pending",
                  "text": final["content"] if final else ""})

        # --- commandes de conversation (traitées ici, jamais envoyées au modèle) ---
        def _command(self, user, conv, text: str) -> None:
            name = text.split()[0].lower()
            reset = False
            if name == "/new":
                old_count = len(app.store.messages(conv["id"]))
                conv = app.store.new_conversation(user["id"])
                reset = True
                answer = ("Nouvelle conversation ouverte. L'agent repart d'un fil vide ; "
                          f"l'ancienne ({old_count} message(s)) reste archivée. "
                          "La mémoire d'équipe et vos engagements sont conservés.")
                app.store.audit(user["id"], "commande", "/new")
            elif name == "/status":
                app.store.add_message(conv["id"], "user", text, created_at=app.now())
                answer = self._status_text(user, conv)
                app.store.audit(user["id"], "commande", "/status")
            elif name == "/help":
                app.store.add_message(conv["id"], "user", text, created_at=app.now())
                answer = COMMANDS_HELP
            else:
                app.store.add_message(conv["id"], "user", text, created_at=app.now())
                answer = f"Commande inconnue : {name}. " + COMMANDS_HELP
            answer_id = 0 if reset else app.store.add_message(conv["id"], "assistant", answer, created_at=app.now())
            payload = b"".join(
                b"data: " + json.dumps(event, ensure_ascii=False).encode("utf-8") + b"\n\n"
                for event in ({"type": "start", "id": answer_id},
                              {"type": "end", "id": answer_id, "status": "done", "text": answer,
                               "command": name, "reset": reset}))
            self._headers(200, "text/event-stream; charset=utf-8", len(payload), {"X-Accel-Buffering": "no"})
            self.wfile.write(payload)

        def _status_text(self, user, conv) -> str:
            started = datetime.fromtimestamp(conv["created_at"], DISPLAY_TZ).strftime("%d/%m/%Y %H:%M")
            messages = app.store.messages(conv["id"])
            engagements = app.store.engagements(user["id"])
            active = [e for e in engagements if e["status"] in ("planifie", "en_preparation", "pret", "en_attente")]
            waiting = [d for d in app.store.drafts(user["id"]) if d["status"] == "en_attente"]
            hermes = app.hermes_for(user["login"])
            engine = ("AUCUN AGENT PERSONNEL" if hermes is None
                      else "joignable" if hermes.healthy() else "INJOIGNABLE")
            policies = []
            if app.session_idle_minutes:
                policies.append(f"après {app.session_idle_minutes} min d'inactivité")
            if app.session_daily_hour >= 0:
                policies.append(f"chaque jour à {app.session_daily_hour}h (Paris)")
            return "\n".join([
                "Rotation auto : " + (" ou ".join(policies) if policies else "désactivée"),
                f"Compte : {user['display_name']} ({user['login']})",
                f"Conversation ouverte depuis le {started} : {len(messages) + 1} message(s)",
                f"Conversations au total : {app.store.conversation_count(user['id'])}",
                f"Session moteur : …{conv['hermes_session_id'][-6:]}",
                f"Moteur Hermès : {engine}",
                f"Engagements actifs : {len(active)} sur {len(engagements)}",
                f"Brouillons à valider : {len(waiting)}",
                ("Mémoire : mémoire personnelle de ce compte (non effacée par /new)" if app.agents is not None
                 else "Mémoire : mémoire d'équipe de l'instance (non effacée par /new)"),
            ])

        # --- engagements et approbations (utilisateur) ----------------------
        def _engagements(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            rows = app.store.engagements(user["id"])
            self._json(200, {"engagements": [
                {"id": r["id"], "client": r["client"], "sujet": r["subject"], "decision": r["decision"],
                 "echeance": r["due_at"], "fuseau": r["due_tz"], "expression": r["due_expression"],
                 "certitude": r["confidence"], "statut": r["status"], "repetition_jours": r["repeat_days"],
                 "estimation": app.engagement_estimate(r)} for r in rows]})

        def _drafts(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            rows = app.store.drafts(user["id"])
            self._json(200, {"drafts": [
                {"id": r["id"], "engagement_id": r["engagement_id"], "cible": r["target"], "corps": r["body"],
                 "empreinte": r["fingerprint"], "sujet": r['subject'], "expediteur": r['sender'],
                 "message_id": r['send_message_id'], "statut": r["status"], "livraison": r["delivery"],
                 "cree": r["created_at"]} for r in rows]})

        def _decide(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            data = self._body()
            if not data:
                return self._json(400, {"error": "requête invalide"})
            try:
                draft_id = int(data.get("id", 0))
            except (TypeError, ValueError):
                return self._json(400, {"error": "identifiant invalide"})
            if type(data.get('approve')) is not bool:
                return self._json(400, {'error': 'approve doit être un booléen'})
            if data['approve']:
                row = app.store.draft(draft_id)
                if row is not None and row["user_id"] == user["id"] and row["status"] == "en_attente":
                    try:
                        mailbox(row["target"])
                    except MailError:
                        app.store.audit(user["id"], "approbation_refusee_adresse_manquante", str(draft_id))
                        return self._json(422, {"error": "adresse manquante : la cible n'est pas une adresse courriel "
                                                         "exacte, brouillon non approuvable"})
                verdict, why = relances.gate(app.store, user["id"], draft_id, app.now(), app.reply_max_age_s)
                if verdict != "ok":
                    return self._json(409, {"error": why, "motif": verdict})
            outcome = app.store.decide_draft(draft_id, data['approve'], user["id"],
                                             str(data.get("empreinte", "")))
            if outcome == "interdit":
                app.store.audit(user["id"], "validation_refusee_proprietaire", str(draft_id))
                return self._json(403, {"error": "seul le propriétaire peut décider de ce brouillon"})
            if outcome == "contenu_modifie":
                app.store.audit(user["id"], "validation_refusée_contenu_modifié", str(draft_id))
                return self._json(409, {"error": "le brouillon a changé : relisez-le avant de décider"})
            if outcome in ("inconnu", "deja_decide"):
                return self._json(409, {"error": "brouillon inconnu ou déjà décidé"})
            app.store.audit(user["id"], "brouillon_" + outcome, str(draft_id))
            self._json(200, {"statut": outcome, "livraison": "approuvé : prêt à envoyer"
                             if outcome == "approuve" else None})

        # --- missions, journal, export, envoi --------------------------------
        def _missions(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            rows = app.store.missions(user["id"], limit=50)
            self._json(200, {"missions": [
                {"id": r["id"], "titre": r["title"], "statut": r["status"],
                 "debut": r["created_at"], "fin": r["ended_at"], "cout": r["cost_usd"],
                 "resultat": r["result"], "arret": r["stop_reason"], "source_cout": r["cost_source"],
                 "seuil_franchi": r["checkin"] == "alerte"} for r in rows],
                "actives": sum(1 for r in rows if r["status"] == "en_cours"),
                "plafond_mission": app.max_mission_usd, "plafond_jour": app.max_day_usd,
                "seuil_alerte": app.limits_for(user["id"])[0], "plafond_mois": app.limits_for(user["id"])[1],
                "depense_mois": round(app.month_spent(user["id"]), 4),
                "depense_24h": round(app.store.cost_since(app.now() - 86400), 4)})

        def _mission_receipt(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            query = parse_qs(urlsplit(self.path).query)
            try:
                mission_id = int((query.get("id") or [""])[0])
            except ValueError:
                return self._json(400, {"error": "identifiant de mission invalide"})
            mission = app.store.mission(mission_id)
            if mission is None or mission["user_id"] != user["id"]:  # reçu personnel : même l'admin n'y accède pas
                return self._json(404, {"error": "mission inconnue"})
            receipt = app.receipt_for(mission)
            if mission["status"] == "en_cours":
                return self._json(409, {"error": "mission en cours : le reçu sera disponible à sa clôture"})
            if receipt is None:  # simple réponse : aucune action, aucun livrable, aucune validation
                return self._json(200, {"receipt": None})
            self._json(200, {"receipt": receipt})

        def _couts_view(self, target) -> dict:
            alert, month = app.limits_for(target["id"])
            tin, tout = app.tarifs()
            return {"compte": target["login"], "seuil_alerte": alert, "plafond_mois": month,
                    "depense_mois": round(app.month_spent(target["id"]), 4),
                    "plafond_mission": app.max_mission_usd, "plafond_jour": app.max_day_usd,
                    "tarif_in_usd_mtok": tin, "tarif_out_usd_mtok": tout,
                    "cout": "estimé : jetons × tarif réglable ; le moteur ne donne pas de coût en dollars"}

        def _couts_get(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            body = self._couts_view(user)
            if user["role"] == "admin":
                body["comptes"] = [self._couts_view(app.store.user_by_login(login)) for login in app.store.user_logins()]
            self._json(200, body)

        def _couts_set(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            if user["role"] != "admin":
                app.store.audit(user["id"], "couts_refuse", "rôle membre")
                return self._json(403, {"error": "réglage réservé à l'administrateur"})
            data = self._body()
            if not data:
                return self._json(400, {"error": "requête invalide"})
            target = app.store.user_by_login(str(data.get("compte", user["login"])))
            if target is None:
                return self._json(404, {"error": "compte inconnu"})
            changes: dict[str, float] = {}
            for field, key, maximum in (("seuil_alerte", "alert", 1000.0), ("plafond_mois", "month", costguard.MAX_USD),
                                        ("tarif_in_usd_mtok", "tin", 1000.0), ("tarif_out_usd_mtok", "tout", 1000.0)):
                if field in data:
                    value = costguard.valid_amount(data[field], positive=key in ("alert", "month"), maximum=maximum)
                    if value is None:
                        return self._json(400, {"error": f"{field} : nombre fini attendu (strictement positif pour "
                                                         "un seuil ou un plafond, jamais « illimité »)"})
                    changes[key] = value
            if not changes:
                return self._json(400, {"error": "aucun réglage fourni"})
            new_alert = changes.get("alert", app.limits_for(target["id"])[0])
            if app.max_mission_usd and new_alert > app.max_mission_usd:
                return self._json(400, {"error": "le seuil d'alerte ne peut pas dépasser le plafond dur par mission "
                                                 f"({app.max_mission_usd} $)"})
            if "alert" in changes or "month" in changes:
                app.store.set_limits(target["id"], changes.get("alert"), changes.get("month"))
            if "tin" in changes:
                app.store.set_setting("tarif_in_usd_mtok", repr(changes["tin"]))
            if "tout" in changes:
                app.store.set_setting("tarif_out_usd_mtok", repr(changes["tout"]))
            app.store.audit(user["id"], "couts_regles", f"{target['login']} " + json.dumps(changes))
            self._json(200, self._couts_view(target))

        def _mission_stop(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            data = self._body()
            if not data:
                return self._json(400, {"error": "requête invalide"})
            try:
                mission_id = int(data.get("id", 0))
            except (TypeError, ValueError):
                return self._json(400, {"error": "identifiant invalide"})
            code = app.store.request_stop(mission_id, user["id"], is_admin=(user["role"] == "admin"))
            if code == "inconnu":
                return self._json(404, {"error": "mission inconnue"})
            if code == "interdit":
                app.store.audit(user["id"], "mission_arret_refuse", str(mission_id))
                return self._json(403, {"error": "cette mission ne vous appartient pas"})
            if code == "deja_terminee":
                return self._json(409, {"error": "mission déjà terminée"})
            mission = app.store.mission(mission_id)
            owner = app.store.user_by_id(mission['user_id']) if mission else None
            hermes = app.hermes_for(owner['login']) if owner is not None else None
            stopped = bool(mission and mission['run_id'] and hermes is not None and hermes.stop(mission['run_id']))
            app.store.audit(user['id'], 'mission_arret', f'{mission_id} moteur={stopped}')
            self._json(200 if stopped else 502,
                       {'statut': 'arret_demande' if stopped else 'arret_non_confirme', 'moteur': stopped,
                        'error': None if stopped else 'le moteur du propriétaire ne confirme pas la demande d’arrêt'})

        def _audit(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            from urllib.parse import parse_qs, urlsplit
            query = parse_qs(urlsplit(self.path).query)
            try:
                limit = int(query.get("limit", ["200"])[0])
            except ValueError:
                limit = 200
            admin = user["role"] == "admin"
            rows = app.store.audit_rows(limit, None if admin else user["id"])
            self._json(200, {"evenements": [
                {"id": r["id"], "quand": r["ts"], "compte": r["user_id"],
                 "action": r["action"], "detail": r["detail"]} for r in rows]})

        def _export(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            if user["role"] != "admin":
                app.store.audit(user["id"], "export_refuse", "rôle membre")
                return self._json(403, {"error": "export réservé à l'administrateur"})
            payload = json.dumps(app.store.export_data(None), ensure_ascii=False, default=str).encode("utf-8")
            app.store.audit(user["id"], "export", f"{len(payload)} octets")
            stamp = datetime.now(DISPLAY_TZ).strftime("%Y%m%d-%H%M")
            self._headers(200, "application/json; charset=utf-8", len(payload),
                          {"Content-Disposition": f'attachment; filename="arpagona-export-{stamp}.json"'})
            self.wfile.write(payload)

        def _draft_send(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            if app.mailer is None:
                return self._json(503, {"error": "envoi courriel non configuré sur cette instance"})
            data = self._body()
            if not data:
                return self._json(400, {"error": "requête invalide"})
            try:
                draft_id = int(data.get("id", 0))
            except (TypeError, ValueError):
                return self._json(400, {"error": "identifiant invalide"})
            verdict, why = relances.gate(app.store, user["id"], draft_id, app.now(), app.reply_max_age_s)
            if verdict != "ok":
                app.store.audit(user["id"], "envoi_refuse_" + verdict, str(draft_id))
                return self._json(409, {"error": why, "motif": verdict})
            # Seul le propriétaire envoie : un admin ne peut pas expédier le brouillon d'un autre compte.
            code, row = app.store.claim_send(draft_id, user["id"], str(data.get("empreinte", "")), is_admin=False)
            if code != "ok" or row is None:
                app.store.audit(user["id"], "envoi_refuse_" + code, str(draft_id))
                messages = {"inconnu": (404, "brouillon inconnu"), "interdit": (403, "brouillon d'un autre compte"),
                            "non_approuve": (409, "le brouillon doit être approuvé avant envoi"),
                            "deja_en_cours": (409, "envoi déjà effectué ou en cours"),
                            "ancien_brouillon": (409, "ancien brouillon sans objet/expéditeur validés : recréez-le"),
                            "contenu_modifie": (409, "le contenu a changé depuis l'approbation : relisez-le")}
                status, message = messages.get(code, (409, "envoi impossible"))
                return self._json(status, {"error": message})
            if row['sender'] != app.mailer.sender:
                app.store.mark_send_failed(draft_id, 'expéditeur configuré différent du message approuvé')
                return self._json(409, {'error': 'expéditeur modifié : recréer et approuver le brouillon'})
            try:
                message_id = app.mailer.send(row['target'], row['subject'], row['body'],
                                            message_id=row['send_message_id'])
            except MailError as exc:
                if exc.uncertain:
                    app.store.mark_send_uncertain(draft_id)
                    app.store.audit(user['id'], 'envoi_inconnu', str(draft_id))
                    return self._json(502, {'error': str(exc), 'statut': 'inconnu'})
                app.store.mark_send_failed(draft_id, str(exc))
                app.store.audit(user["id"], "envoi_echec", f"{draft_id} {exc}")
                return self._json(502, {"error": f"envoi échoué : {exc}"})
            app.store.mark_sent(draft_id, message_id)
            app.store.audit(user["id"], "envoi", f"{draft_id} {message_id}")
            self._json(200, {"statut": "envoye", "message_id": message_id})

        # --- tâches de fond (navigateur) : tout est filtré par le compte connecté ---------
        def _task_id(self, source) -> int | None:
            try:
                return int(source)
            except (TypeError, ValueError):
                return None

        def _task_call(self, fn, *args) -> None:
            try:
                self._json(200, fn(*args))
            except TaskError as exc:
                self._json(exc.status, {"error": exc.message})
            except HermesError:
                self._json(502, {"error": "moteur indisponible"})

        def _tasks_list(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            app.tasks.refresh(user)
            self._json(200, app.tasks.listing(user))

        def _comptes_rendus(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            query = parse_qs(urlsplit(self.path).query)
            app.tasks.refresh(user)
            limit = (query.get("limite") or ["30"])[0]
            self._json(200, app.tasks.comptes_rendus(user, (query.get("avant") or [None])[0], int(limit) if limit.isdigit() else 30))

        def _task_show(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            task_id = self._task_id((parse_qs(urlsplit(self.path).query).get("id") or [""])[0])
            if task_id is None:
                return self._json(400, {"error": "identifiant invalide"})
            self._task_call(app.tasks.fiche, user, task_id)

        def _task_reply(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            data = self._body()
            task_id = self._task_id(data.get("id")) if data else None
            if data is None or task_id is None or not isinstance(data.get("text"), str):
                return self._json(400, {"error": "requête invalide"})
            decision = data.get('decision_id')
            if 'decision_id' in data and (not isinstance(decision, str) or len(decision) > 24 or not decision):
                return self._json(400, {"error": "décision invalide"})
            self._task_call(app.tasks.reply, user, task_id, data["text"], decision)

        def _task_stop(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            data = self._body()
            task_id = self._task_id(data.get("id")) if data else None
            if task_id is None:
                return self._json(400, {"error": "requête invalide"})
            self._task_call(app.tasks.stop, user, task_id)

        # --- routes internes (outils du plugin) -----------------------------
        def _service_user(self):
            """Authentifie l'appel d'outil et rattache la session Hermès à un utilisateur."""
            token = self.headers.get("X-Arpagona-Service", "")
            session = self.headers.get("X-Hermes-Session", "")
            if app.agents is not None:
                # Un jeton n'ouvre que les sessions de SON propriétaire : l'agent de l'un ne peut pas
                # agir au nom de l'autre, même avec un identifiant de session valide.
                owner = app.agents.owner_of_token(token) if token else None
                if not owner or not session:
                    return None
                row = app.store.user_for_hermes_session(session)
                return row if row and row["login"] == owner else None
            if not app.service_token or not hmac.compare_digest(token, app.service_token):
                return None
            return app.store.user_for_hermes_session(session) if session else None

        def _internal_compta(self, method: str) -> None:
            """Outil agent Compta : brouillons de devis seulement, pour le compte lié à la session. Validation = 403."""
            user = self._service_user()
            if not user:
                return self._json(401, {"error": "service non autorisé"})
            if app.perso is None or not app.perso.allowed(user["login"], "compta"):
                return self._json(404, {"error": "inconnu"})
            parts = [s for s in urlsplit(self.path).path.split("/") if s][2:]
            body = None
            if method == "POST":
                body = self._body(require_marker=False)
                if body is None:
                    return self._json(400, {"error": "requête invalide"})
            reply = app.perso.handle_agent(user["login"], method, parts, body)
            if method == "POST":
                app.store.audit(user["id"], f"agent_compta_{'_'.join(parts)}"[:60], str(reply.status))
            return self._json(reply.status, reply.payload)

        def _internal_engagements(self) -> None:
            user = self._service_user()
            if not user:
                return self._json(401, {"error": "service non autorisé"})
            rows = app.store.engagements(user["id"])
            self._json(200, {"engagements": [
                {"id": r["id"], "client": r["client"], "sujet": r["subject"], "decision": r["decision"],
                 "echeance": r["due_at"], "fuseau": r["due_tz"], "certitude": r["confidence"],
                 "statut": r["status"]} for r in rows]})

        def _internal_record(self) -> None:
            user = self._service_user()
            if not user:
                return self._json(401, {"error": "service non autorisé"})
            data = self._body(require_marker=False)
            if not data:
                return self._json(400, {"error": "requête invalide"})
            try:
                client, subject, decision, confidence = validate_fields(
                    str(data.get("client", "")), str(data.get("sujet", "")),
                    str(data.get("decision", "")), str(data.get("certitude", "")))
                due_at, due_tz, expression = parse_due(str(data.get("echeance", "")))
            except InvalidEngagement as exc:
                return self._json(400, {"error": str(exc)})
            repeat = data.get("repetition_jours")
            if repeat is not None and (type(repeat) is not int or not 1 <= repeat <= 366):
                return self._json(400, {"error": "repetition_jours : entier de 1 à 366"})
            engagement_id = app.store.add_engagement(user["id"], client, subject, decision, due_at, due_tz,
                                                     expression, confidence, None, repeat_days=repeat)
            app.store.audit(user["id"], "engagement_enregistré", f"{engagement_id} {client}")
            self._json(201, {"id": engagement_id, "statut": "planifie", "echeance": due_at, "fuseau": due_tz})

        def _internal_draft(self) -> None:
            user = self._service_user()
            if not user:
                return self._json(401, {"error": "service non autorisé"})
            data = self._body(require_marker=False)
            if not data:
                return self._json(400, {"error": "requête invalide"})
            try:
                engagement_id = int(data.get("engagement_id", 0))
            except (TypeError, ValueError):
                return self._json(400, {"error": "engagement invalide"})
            engagement = app.store.engagement(engagement_id)
            if not engagement or engagement["user_id"] != user["id"]:
                return self._json(404, {"error": "engagement inconnu"})
            target = str(data.get("cible", "")).strip()
            body = str(data.get("corps", "")).strip()
            if not target or not body or len(body) > 8000:
                return self._json(400, {"error": "cible ou corps manquant"})
            try:
                target = mailbox(target)
            except MailError:
                return self._json(422, {"error": "cible : adresse courriel exacte requise (pas un nom) ; "
                                                 "reprenez l'adresse du dossier, ne la devinez pas"})
            subject = 'ARPAGONA — ' + engagement['subject']
            sender = app.mailer.sender if app.mailer is not None else 'contact@arpagona.com'
            draft_id = app.store.add_draft(engagement_id, user["id"], target, body,
                                           mail_fingerprint(target, subject, body, sender), subject, sender)
            app.store.release_engagement(engagement_id, "en_attente")
            app.store.audit(user["id"], "brouillon_créé", f"{draft_id} engagement {engagement_id}")
            self._json(201, {"id": draft_id, "statut": "en_attente"})

        # --- devis, réponses et relances ----------------------------------------
        def _when(self, value):
            if type(value) in (int, float) and not isinstance(value, bool):
                return float(value)
            return parse_due(str(value or ""))[0]

        def _relance_error(self, exc: "relances.RelanceError"):
            return self._json(exc.status, {"error": str(exc), **exc.extra})

        def _devis_view(self, user) -> list[dict]:
            now = app.now()
            by_quote = {f["quote_id"]: f for f in app.store.followups_for(user["id"])}
            out = []
            for q in app.store.quotes(user["id"]):
                contacts = relances.contact_views(app.store, q)
                state, reply = relances.reply_state(app.store, q, now, app.reply_max_age_s)
                out.append({"id": q["id"], "ref": q["ref"], "client": q["client"], "objet": q["subject"],
                            "envoye_le": q["sent_at"], "relance_le": q["follow_at"], "contacts": contacts,
                            "reponse": {"etat": state, "recue_le": reply["received_at"] if reply else None,
                                        "de": reply["sender"] if reply else None},
                            "relance": relances.followup_view(app.store, q, by_quote.get(q["id"]), contacts)})
            return out

        def _devis_list(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            last = app.store.feed_last(user["id"])
            source = {"configuree": last is not None, "source": last[0] if last else None,
                      "derniere_lecture": last[1] if last else None,
                      "a_jour": bool(last and last[1] >= app.now() - app.reply_max_age_s)}
            self._json(200, {"devis": self._devis_view(user), "validite_source_s": app.reply_max_age_s, "source": source})

        def _record_quote(self, user, data) -> None:
            try:
                ref, client, subject = (str(data.get(k, "")).strip() for k in ("ref", "client", "objet"))
                if not ref or not client or not subject or max(len(ref), len(client), len(subject)) > 300:
                    raise relances.RelanceError(422, "ref, client et objet sont obligatoires")
                sent, follow = self._when(data.get("envoye_le")), self._when(data.get("relance_le"))
                contacts = relances.parse_contacts(data.get("contacts"))
            except InvalidEngagement as exc:
                return self._json(422, {"error": str(exc)})
            except relances.RelanceError as exc:
                return self._relance_error(exc)
            if follow < sent:
                return self._json(422, {"error": "la relance ne peut pas précéder l'envoi du devis"})
            if app.store.quote_by_ref(user["id"], ref):
                return self._json(409, {"error": "ce devis existe déjà"})
            quote_id = app.store.add_quote(user["id"], ref, client, subject, sent, follow, contacts)
            app.store.audit(user["id"], "devis_enregistré", ref)
            relances.scan_user(app.store, user["id"], app.now(), app.reply_max_age_s)
            self._json(201, {"id": quote_id})

        def _devis_add(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            data = self._body()
            if not data:
                return self._json(400, {"error": "requête invalide"})
            self._record_quote(user, data)

        def _owned_quote(self, user, data):
            try:
                quote = app.store.quote(int(data.get("id", 0)))
            except (TypeError, ValueError):
                quote = None
            return quote if quote and quote["user_id"] == user["id"] else None

        def _devis_confirm(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            data = self._body()
            quote = self._owned_quote(user, data or {})
            if not quote:
                return self._json(404, {"error": "devis inconnu"})
            app.store.attest_no_reply(quote["id"], app.now())
            app.store.audit(user["id"], "devis_aucune_reponse_confirmee", quote["ref"])
            relances.scan_user(app.store, user["id"], app.now(), app.reply_max_age_s)
            self._json(200, {"statut": "confirme", "valable_s": app.reply_max_age_s})

        def _devis_reply(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            data = self._body()
            quote = self._owned_quote(user, data or {})
            if not quote:
                return self._json(404, {"error": "devis inconnu"})
            sender = str((data or {}).get("de") or "déclaré par l'utilisateur")[:200]
            app.store.add_reply(quote["id"], max(app.now(), quote["sent_at"]), sender, "manuel")
            app.store.audit(user["id"], "devis_reponse_declaree", quote["ref"])
            relances.scan_user(app.store, user["id"], app.now(), app.reply_max_age_s)
            self._json(200, {"statut": "reponse_enregistree"})

        def _relance_prepare(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            data = self._body()
            if not data:
                return self._json(400, {"error": "requête invalide"})
            try:
                fid = int(data.get("id", 0))
            except (TypeError, ValueError):
                return self._json(400, {"error": "identifiant invalide"})
            sender = app.mailer.sender if app.mailer is not None else "contact@arpagona.com"
            try:
                draft_id, status, already = relances.prepare(app.store, user, fid, data.get("contact_id"),
                                                             app.now(), app.reply_max_age_s, sender)
            except relances.RelanceError as exc:
                return self._relance_error(exc)
            self._json(status, {"draft_id": draft_id, "statut": "en_attente", "deja_prepare": already})

        def _relance_snooze(self) -> None:
            user = self._user()
            if not user:
                return self._json(401, {"error": "non connecté"})
            data = self._body()
            if not data:
                return self._json(400, {"error": "requête invalide"})
            try:
                fid = int(data.get("id", 0))
            except (TypeError, ValueError):
                return self._json(400, {"error": "identifiant invalide"})
            try:
                until = relances.snooze(app.store, user, fid, data.get("jours"), app.now())
            except relances.RelanceError as exc:
                return self._relance_error(exc)
            self._json(200, {"statut": "reportee", "jusqu_au": until})

        def _internal_devis(self) -> None:
            user = self._service_user()
            if not user:
                return self._json(401, {"error": "service non autorisé"})
            data = self._body(require_marker=False)
            if not data:
                return self._json(400, {"error": "requête invalide"})
            self._record_quote(user, data)

        def _internal_replies(self) -> None:
            """Flux de réponses d'une source autorisée du compte (boîte, CRM) : réponses + instant de synchronisation."""
            user = self._service_user()
            if not user:
                return self._json(401, {"error": "service non autorisé"})
            data = self._body(require_marker=False)
            if not data:
                return self._json(400, {"error": "requête invalide"})
            source = str(data.get("source", "")).strip()
            items = data.get("reponses")
            try:
                synced = self._when(data.get("synchronise_le"))
            except InvalidEngagement:
                return self._json(400, {"error": "synchronise_le : instant ISO 8601 avec fuseau ou horodatage"})
            if not source or len(source) > 80 or not isinstance(items, list) or len(items) > 5000:
                return self._json(400, {"error": "source et reponses obligatoires"})
            if synced > app.now() + 300:
                return self._json(400, {"error": "synchronise_le est dans le futur : un flux ne peut pas se déclarer à jour d'avance"})
            added = ignored = 0
            for item in items:
                try:
                    quote = app.store.quote_by_ref(user["id"], str(item.get("ref", "")))
                    received = self._when(item.get("recu_le"))
                except (AttributeError, InvalidEngagement):
                    ignored += 1
                    continue
                if quote is None:
                    ignored += 1  # référence inconnue de CE compte : jamais rattachée à un autre
                    continue
                added += int(app.store.add_reply(quote["id"], received, str(item.get("de", ""))[:200], source))
            app.store.set_feed(user["id"], source, synced)
            app.store.audit(user["id"], "flux_reponses", f"{source} +{added} ignorées {ignored}")
            relances.scan_user(app.store, user["id"], app.now(), app.reply_max_age_s)
            self._json(200, {"ajoutees": added, "ignorees": ignored})

        def _internal_task_launch(self) -> None:
            user = self._service_user()
            if not user:
                return self._json(401, {"error": "service non autorisé"})
            data = self._body(require_marker=False)
            if not data:
                return self._json(400, {"error": "requête invalide"})
            conv = app.store.conversation_by_session(self.headers.get("X-Hermes-Session", ""))
            if conv is None or conv["user_id"] != user["id"]:
                return self._json(403, {"error": "seule la conversation du chat peut lancer une tâche"})
            self._task_call(app.tasks.launch, user, conv, str(data.get("titre", "")),
                            str(data.get("condition_fin", "")), str(data.get("brief", "")))

        def _internal_task_list(self) -> None:
            user = self._service_user()
            if not user:
                return self._json(401, {"error": "service non autorisé"})
            self._json(200, app.tasks.listing(user))

        def _internal_task_question(self) -> None:
            user = self._service_user()
            if not user:
                return self._json(401, {"error": "service non autorisé"})
            data = self._body(require_marker=False)
            if not data:
                return self._json(400, {"error": "requête invalide"})
            self._task_call(app.tasks.ask, user, self.headers.get("X-Hermes-Session", ""),
                            str(data.get("question", "")), data.get('consequences', ''))

        def _internal_task_progress(self) -> None:
            user = self._service_user()
            if not user:
                return self._json(401, {"error": "service non autorisé"})
            data = self._body(require_marker=False)
            if not data:
                return self._json(400, {"error": "requête invalide"})
            self._task_call(app.tasks.progress, user, self.headers.get("X-Hermes-Session", ""), data)

        def _internal_task_reply(self) -> None:
            user = self._service_user()
            if not user:
                return self._json(401, {"error": "service non autorisé"})
            data = self._body(require_marker=False)
            task_id = self._task_id(data.get("id")) if data else None
            if task_id is None:
                return self._json(400, {"error": "requête invalide"})
            if app.store.conversation_by_session(self.headers.get("X-Hermes-Session", "")) is None:
                return self._json(403, {"error": "seule la conversation du chat peut répondre à une tâche"})
            self._task_call(app.tasks.reply, user, task_id, str(data.get("reponse", "")))

    return Handler


def start_demo_pme(app: App, interval_s: float = 20.0) -> threading.Thread:
    """Cycle quotidien persistant de la PME fictive + exécution des notes par l'agent réel.

    Le déclencheur quotidien ne tourne que si `app.demo_pme` est chargé (instance dédiée).
    Les erreurs sont silencieuses pour ne jamais tuer le fil.
    """
    def loop() -> None:
        while True:
            try:
                if app.demo_pme is not None:
                    app.demo_pme.cycle_quotidien()
            except Exception:
                pass
            try:
                if app.demo_pme is not None and app.demo_pme_agent_auto and app.demo_pme_agent_lock.acquire(blocking=False):
                    try:
                        app.demo_pme.agent_executer(app.hermes)
                    finally:
                        app.demo_pme_agent_lock.release()
            except Exception:
                pass
            time.sleep(interval_s)

    thread = threading.Thread(target=loop, name="demo-pme-quotidien", daemon=True)
    thread.start()
    return thread


def trigger_pass(app: App) -> dict:
    """Un passage de détection des relances de devis, pour chaque compte, chacun avec ses seules données."""
    totals: dict[str, int] = {}
    for user_id in app.store.user_ids():
        for key, value in relances.scan_user(app.store, user_id, app.now(), app.reply_max_age_s).items():
            totals[key] = totals.get(key, 0) + value
    return totals


def start_trigger(app: App, interval_s: float = 30.0) -> threading.Thread:
    """Déclencheur d'échéances : réveille l'agent pour un engagement arrivé à terme, sans cron externe."""

    def loop() -> None:
        while True:
            try:
                due = app.store.claim_due(time.time())
                if due:
                    run_due_engagement(app, due)
            except Exception:  # le déclencheur ne doit jamais mourir
                pass
            try:
                trigger_pass(app)
            except Exception:
                pass
            time.sleep(interval_s)

    thread = threading.Thread(target=loop, name="echeances", daemon=True)
    thread.start()
    return thread


def schedule_next_passage(app: App, engagement) -> int | None:
    """Tâche récurrente : prépare le prochain passage (même série, échéance future) ; None si unique."""
    days = engagement["repeat_days"]
    if not days:
        return None
    due = float(engagement["due_at"])
    while due <= app.now():
        due += days * 86400
    return app.store.add_engagement(
        engagement["user_id"], engagement["client"], engagement["subject"], engagement["decision"], due,
        engagement["due_tz"], engagement["due_expression"], engagement["confidence"], None,
        repeat_days=days, series_id=engagement["series_id"] or engagement["id"])


def run_due_engagement(app: App, engagement: dict) -> None:
    conv = app.store.conversation_for(engagement["user_id"])
    owner = app.store.user_by_id(engagement["user_id"])
    hermes = app.hermes_for(owner["login"]) if owner else None
    if hermes is None:
        app.store.release_engagement(engagement["id"], "planifie")
        return
    month_cap = app.limits_for(engagement["user_id"])[1]
    if month_cap and app.month_spent(engagement["user_id"]) >= month_cap:
        app.store.audit(engagement["user_id"], "échéance_refusée_plafond_mensuel", str(engagement["id"]))
        app.store.release_engagement(engagement["id"], "planifie")
        return
    prompt = (
        "Échéance atteinte. Engagement enregistré :\n"
        f"- client : {engagement['client']}\n- sujet : {engagement['subject']}\n"
        f"- décision : {engagement['decision']}\n- échéance : {engagement['due_expression']}\n\n"
        "Prépare un brouillon de relance avec l'outil arpagona_draft_create. "
        "Rappelle le motif et la décision dans le corps. N'envoie rien."
    )
    base = hermes.session_counters(conv["hermes_session_id"])
    try:
        # La clé porte la session (aléatoire, propre au compte) et le numéro de tentative : un numéro de
        # ligne seul peut être réattribué par SQLite, et une nouvelle tentative doit relancer une exécution.
        run_id = hermes.start_run(
            prompt, conv["hermes_session_id"],
            f"arpagona-{conv['hermes_session_id']}-echeance-{engagement['id']}-{engagement['attempts']}")
    except HermesError:
        app.store.release_engagement(engagement["id"], "planifie")
        return
    # Le passage est une mission suivie : son coût alimente l'estimation des tâches planifiées.
    mission_id = app.store.start_mission(
        engagement["user_id"], conv["id"], run_id, "Échéance : " + engagement["subject"],
        base["input"] if base else None, base["output"] if base else None, engagement["id"])
    app.start_watch(mission_id, hermes)
    deadline = time.time() + 240
    while time.time() < deadline:
        try:
            state, usage, output, cost, source = app.usage_status(hermes, run_id)
        except HermesError:
            time.sleep(5)
            continue
        if state in TERMINAL:
            notice = app.close_run(app.store.mission(mission_id), state, output, cost, source, hermes)
            app.store.audit(engagement["user_id"], "échéance_traitée", f"{engagement['id']} {state}")
            if notice is not None:
                app.store.add_message(conv["id"], "assistant", notice, created_at=app.now())
            fresh = app.store.engagement(engagement["id"])
            if fresh and fresh["status"] == "en_preparation":
                app.store.release_engagement(engagement["id"], "planifie")
            else:
                schedule_next_passage(app, engagement)
            return
        time.sleep(3)


def main() -> None:
    db_path = os.environ.get("ARPAGONA_DB", "/var/lib/arpagona-api/arpagona.db")
    key_file = os.environ.get("ARPAGONA_HERMES_KEY_FILE", "/etc/arpagona-api/hermes_key")
    static_dir = Path(os.environ.get("ARPAGONA_STATIC_DIR", "/opt/arpagona/current/apps/mission-control-web"))
    host = os.environ.get("ARPAGONA_BIND", "127.0.0.1")
    port = int(os.environ.get("ARPAGONA_PORT", "8700"))
    hermes = HermesClient(os.environ.get("ARPAGONA_HERMES_URL", "http://127.0.0.1:8642"),
                          Path(key_file).read_text(encoding="ascii").strip())
    app = App(Store(db_path), hermes, static_dir, os.environ.get("ARPAGONA_COOKIE_SECURE", "0") == "1",
              session_idle_minutes=int(os.environ.get("ARPAGONA_SESSION_IDLE_MINUTES", "240")),
              session_daily_hour=int(os.environ.get("ARPAGONA_SESSION_DAILY_HOUR", "4")),
              max_mission_usd=float(os.environ.get("ARPAGONA_MAX_MISSION_USD", "0.50")),
              max_day_usd=float(os.environ.get("ARPAGONA_MAX_DAY_USD", "5.00")),
              max_month_usd=float(os.environ.get("ARPAGONA_MAX_MONTH_USD", str(costguard.DEFAULT_MONTH_USD))),
              alert_usd=float(os.environ.get("ARPAGONA_ALERT_MISSION_USD", str(costguard.DEFAULT_ALERT_USD))),
              mailer=Mailer.from_env(),
              reply_max_age_s=float(os.environ.get("ARPAGONA_REPLY_MAX_AGE_S", str(relances.DEFAULT_MAX_AGE_S))),
              modules_dir=Path(os.environ.get("ARPAGONA_MODULES_DIR", modules_lib.DEFAULT_DIR)))
    bridge_file = os.environ.get("ARPAGONA_BRIDGE_KEY_FILE", "")
    if bridge_file and Path(bridge_file).is_file():
        app.bridge_key = Path(bridge_file).read_text().strip().encode("ascii")
        app.bridge_logins = {x for x in os.environ.get("ARPAGONA_BRIDGE_LOGINS", "thibaud").split(",") if x}
    access_file = os.environ.get("ARPAGONA_ACCESS_SECRET_FILE", "")
    if access_file and Path(access_file).is_file():
        app.access_secret = Path(access_file).read_text().strip()
        for pair in os.environ.get("ARPAGONA_ACCESS_LOGINS", "").split(","):
            email, _, login = pair.partition("=")
            if email.strip() and login.strip():
                app.access_logins[email.strip().lower()] = login.strip()
    token_file = os.environ.get("ARPAGONA_SERVICE_TOKEN_FILE", "")
    app.service_token = Path(token_file).read_text(encoding="ascii").strip() if token_file else ""
    kanban_file = os.environ.get("ARPAGONA_KANBAN_TOKEN_FILE", "")
    if kanban_file:
        kanban_token = Path(kanban_file).read_text(encoding="ascii").strip()
        if kanban_token:
            app.kanban = KanbanClient(kanban_token, os.environ.get("ARPAGONA_KANBAN_URL", "http://127.0.0.1:8701"))
    memory_file = os.environ.get("ARPAGONA_MEMORY_FILE", "")
    if memory_file:
        conf = MemoireConfig.load(memory_file)
        app.memoire = Memoire(conf, MemoireConsole(conf.console_url, conf.console_token))
    registry_file = os.environ.get("ARPAGONA_AGENTS_FILE", "")
    if registry_file:
        app.agents = AgentRegistry.load(registry_file)
    module_key_file = os.environ.get("ARPAGONA_MODULES_KEY_FILE", "")
    if module_key_file and Path(module_key_file).is_file():
        app.module_key = Path(module_key_file).read_text(encoding="ascii").strip()
    demo_logins = {x.strip() for x in os.environ.get("ARPAGONA_DEMO_LOGINS", "thibaud").split(",") if x.strip()}
    if os.environ.get("ARPAGONA_DEMO_LAURA", "1") == "1" and demo_logins:
        try:
            demo_dir = Path(os.environ.get("ARPAGONA_DEMO_DIR", str(Path(db_path).parent / "demo")))
            demo_dir.mkdir(parents=True, exist_ok=True)
            app.demo, app.demo_logins = DemoLaura(demo_dir / "demo-laura.db"), demo_logins   # fichier SQLite dédié, jamais celui d'Atlas
        except (OSError, ValueError) as exc:   # la démo est accessoire : jamais de panne d'Atlas à cause d'elle
            print(f"mode démo Laura indisponible : {exc}", flush=True)
    if os.environ.get("ARPAGONA_DEMO_PME", "0") == "1":
        try:
            demo_dir = Path(os.environ.get("ARPAGONA_DEMO_DIR", str(Path(db_path).parent / "demo")))
            demo_dir.mkdir(parents=True, exist_ok=True)
            app.demo_pme = DemoPme(demo_dir / "demo-pme.db",
                                   graine=int(os.environ.get("ARPAGONA_DEMO_PME_SEED", str(PME_SEED))),
                                   heure=os.environ.get("ARPAGONA_DEMO_PME_HEURE", PME_HEURE))
            app.demo_pme_agent_auto = os.environ.get("ARPAGONA_DEMO_PME_AGENT_AUTO", "1") == "1"
            start_demo_pme(app, float(os.environ.get("ARPAGONA_DEMO_PME_INTERVAL", "20")))
        except (OSError, ValueError) as exc:   # la démo ne doit jamais empêcher le service de démarrer
            print(f"demo PME indisponible : {exc}", flush=True)
    # Émetteurs Compta de CETTE installation : fichier de configuration propre, jamais déduit du code ni copié d'ailleurs.
    # Absent = Compta vide (aucun émetteur, aucune donnée).
    compta_lib.charger_entites(os.environ.get("ARPAGONA_COMPTA_ENTITIES_FILE", ""))
    perso_root = Path(os.environ.get("ARPAGONA_PERSONAL_DIR", str(Path(db_path).parent / "perso")))
    app.perso = Perso(perso_root, parse_grants(os.environ.get("ARPAGONA_PERSONAL_MODULES")), kanban_for=app.kanban_for)
    start_trigger(app, float(os.environ.get("ARPAGONA_TRIGGER_INTERVAL", "30")))
    app.resume_watchers()
    server = ThreadingHTTPServer((host, port), make_handler(app))
    server.daemon_threads = True
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        app.stop_watchers()   # arrêt borné des surveillants avant la fermeture de SQLite
        app.store.close()


if __name__ == "__main__":
    main()
