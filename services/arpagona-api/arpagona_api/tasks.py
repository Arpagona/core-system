"""Tâches de fond lancées depuis le chat (Fil vivant T2), cloisonnées par compte.

Une tâche = une exécution Hermès sur une SESSION PROPRE (``arpagona-task-<id>``), suivie comme une
mission : les plafonds de coût (mission, jour, mois) s'appliquent comme pour un tour de chat.
Une réponse de l'utilisateur reprend la MÊME session (nouvelle exécution, même historique).

Règle de sécurité : toute lecture et toute écriture porte sur ``user_id``. Une tâche d'un autre
compte est introuvable (404, jamais 403 : on ne révèle pas son existence).
Coupure : ``ARPAGONA_TASKS=0`` désactive les routes et les consignes.
"""
from __future__ import annotations

import json
import os
import secrets
import threading
import time

from .hermes import TERMINAL, HermesClient, HermesError
from .receipt import tool_name
from .task_progress import normalize_plan

MAX_OPEN = 8
MAX_TITLE, MAX_DONE, MAX_BRIEF, MAX_QUESTION, MAX_REPLY = 120, 500, 4000, 1500, 4000
STATUS_LABEL = {"en_cours": "en cours", "attend": "t'attend", "terminee": "terminée",
                "echouee": "en échec", "arretee": "arrêtée"}

TASK_INSTRUCTIONS = (
    "Tu exécutes une TÂCHE DE FOND lancée depuis le chat de l'utilisateur. Condition de fin : {done}. "
    "Travaille de façon autonome et termine par un résumé court du résultat. Si une décision de "
    "l'utilisateur est indispensable pour continuer, appelle UNE fois l'outil arpagona_tache_question "
    "(question courte, réponse simple, conséquences), puis termine ton tour sans attendre : la réponse reprendra cette "
    "session. Ne lance pas d'autre tâche. Publie un plan avec arpagona_tache_progression avant de commencer "
    "et après chaque étape vérifiée : envoie à chaque fois le plan complet, garde les étapes déjà faites et "
    "n'indique done=true qu'après vérification."
)
CHAT_INSTRUCTIONS = (
    "Tâches de fond ouvertes de cet utilisateur. Quand il répond à une tâche qui l'attend, appelle "
    "arpagona_tache_repondre avec son identifiant. Si son message pourrait viser deux tâches, ou aucune, "
    "demande laquelle ; ne devine jamais."
)


class TaskError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class TaskService:
    def __init__(self, app):
        self.app = app
        self.enabled = os.environ.get("ARPAGONA_TASKS", "1") != "0"

    # --- consignes injectées au tour de chat ---------------------------------
    def instructions(self, user) -> str | None:
        if not self.enabled:
            return None
        open_tasks = self.app.store.tasks(user["id"], open_only=True)
        if not open_tasks:
            return None  # rien à router : le tour reste identique à un tour sans tâche
        lines = [CHAT_INSTRUCTIONS]
        for t in reversed(open_tasks):
            line = f"- #{t['id']} « {t['title']} » : {STATUS_LABEL[t['status']]}"
            if t["status"] == "attend" and t["question"]:
                line += f" — question posée : {t['question']}"
            lines.append(line)
        return "\n".join(lines)

    # --- lancement ------------------------------------------------------------
    def launch(self, user, conv, title: str, done_when: str, brief: str) -> dict:
        app = self.app
        if not self.enabled:
            raise TaskError(503, "tâches de fond désactivées")
        title, done_when, brief = title.strip(), done_when.strip(), brief.strip()
        if not title or not done_when or not brief:
            raise TaskError(400, "titre, condition de fin et brief sont obligatoires")
        if len(title) > MAX_TITLE or len(done_when) > MAX_DONE or len(brief) > MAX_BRIEF:
            raise TaskError(400, "titre, condition de fin ou brief trop long")
        hermes = app.hermes_for(user["login"])
        if hermes is None:
            raise TaskError(503, "aucun agent personnel n'est configuré pour ce compte")
        refusal = app.cap_refusal(user)
        if refusal:
            raise TaskError(429, refusal)
        if app.store.open_task_count(user["id"]) >= MAX_OPEN:
            raise TaskError(429, f"déjà {MAX_OPEN} tâches ouvertes : attendez la fin de l'une d'elles")
        task_id = app.store.add_task(user["id"], conv["id"], app.store.last_user_message_id(conv["id"]),
                                     title, done_when, brief)
        task = app.store.task(task_id, user["id"])
        try:
            self._start(user, task, brief, hermes)
        except HermesError:
            app.store.finish_task(task_id, user["id"], "echouee", "Le moteur est indisponible.")
            raise TaskError(502, "moteur indisponible") from None
        app.store.audit(user["id"], "tache_lancee", f"{task_id} {title[:60]}")
        return {"id": task_id, "statut": "en_cours"}

    def _start(self, user, task, text: str, hermes: HermesClient) -> None:
        app, store = self.app, self.app.store
        session = task["hermes_session_id"]
        base = hermes.session_counters(session)
        seq = task["run_seq"] or 1
        try:
            run_id = hermes.start_run(text, session, f"arpagona-{session}-run-{seq}",
                                      instructions=TASK_INSTRUCTIONS.format(done=task["done_when"]))
        except HermesError as exc:
            store.audit(user["id"], "tache_echec_lancement", f"{task['id']} {exc}")
            raise
        tok_in0, tok_out0 = (base["input"], base["output"]) if base else (None, None)
        mission_id = store.start_mission(user["id"], task["conversation_id"], run_id, "Tâche : " + task["title"],
                                         tok_in0, tok_out0, task_id=task["id"])
        store.set_task_run(task["id"], user["id"], run_id, seq)
        app.start_watch(mission_id, hermes)
        threading.Thread(target=self._follow, args=(user["id"], mission_id, run_id, hermes),
                         name=f"tache-{task['id']}", daemon=True).start()

    def _follow(self, user_id: int, mission_id: int, run_id: str, hermes: HermesClient) -> None:
        """Étapes (noms d'outils, pour la fiche) puis règlement d'après le moteur."""
        try:
            for event in hermes.events(run_id):
                if event.get("event") == "tool.started":
                    name = tool_name(event.get("tool", ""))
                    if name:
                        self.app.store.record_mission_tool(user_id, mission_id, name)
        except Exception:
            pass
        for _ in range(30):
            try:
                if self.settle_run(run_id, hermes):
                    return
            except Exception:  # base fermée à l'arrêt du service : le suivi s'arrête sans bruit
                return
            time.sleep(1)

    # --- question de l'agent de la tâche --------------------------------------
    def progress(self, user, session: str, value) -> dict:
        task = self.app.store.task_by_session(session, user['id'])
        if task is None:
            raise TaskError(403, 'seule la session de la tâche peut publier son plan')
        try:
            plan = normalize_plan(value)
        except ValueError as exc:
            raise TaskError(400, str(exc)) from None
        plan['updated_at'] = self.app.now()
        if not self.app.store.publish_task_progress(task['id'], user['id'], json.dumps(plan, ensure_ascii=False)):
            raise TaskError(409, 'la tâche n’est pas en cours')
        return {'progress': plan}

    def ask(self, user, session: str, question: str, consequences: str = '') -> dict:
        question = question.strip()
        if not question or len(question) > MAX_QUESTION:
            raise TaskError(400, "question vide ou trop longue")
        task = self.app.store.task_by_session(session, user["id"])
        if task is None:
            raise TaskError(403, "seule une tâche de fond peut poser une question")
        if not isinstance(consequences, str) or len(consequences.strip()) > MAX_QUESTION:
            raise TaskError(400, 'conséquences invalides ou trop longues')
        if not self.app.store.ask_task(task["id"], user["id"], question, consequences.strip(), secrets.token_hex(12)):
            raise TaskError(409, "la tâche n'est pas en cours")
        self._post(user, task, f"❓ La tâche « {task['title']} » t'attend : {question}")
        self.app.store.audit(user["id"], "tache_question", str(task["id"]))
        return {"statut": "attend"}

    # --- réponse (UI ou outil de l'agent du chat) -----------------------------
    def reply(self, user, task_id: int, text: str, decision_id: str | None = None) -> dict:
        app, store = self.app, self.app.store
        if not self.enabled:
            raise TaskError(503, "tâches de fond désactivées")
        text = text.strip()
        if not text or len(text) > MAX_REPLY:
            raise TaskError(400, "réponse vide ou trop longue")
        task = store.task(task_id, user["id"])
        if task is None:
            raise TaskError(404, "tâche inconnue")
        if task["status"] != "attend":
            raise TaskError(409, "cette tâche n'attend pas de réponse")
        decision_key = task['decision_key'] or 'legacy'
        if decision_id is not None and decision_id != decision_key:
            raise TaskError(409, 'cette décision n’est plus en attente')
        hermes = app.hermes_for(user["login"])
        if hermes is None:
            raise TaskError(503, "aucun agent personnel n'est configuré pour ce compte")
        old_run = task["run_id"]
        if old_run:  # le tour précédent doit être fini : on le règle d'abord (mission close, tâche inchangée)
            try:
                finished = hermes.run_status(old_run).get("status") in TERMINAL
            except HermesError:
                raise TaskError(502, "moteur indisponible") from None
            if not finished:
                raise TaskError(409, "la tâche termine encore son tour : réessayez dans un instant")
            self.settle_run(old_run, hermes)
        refusal = app.cap_refusal(user)
        if refusal:
            raise TaskError(429, refusal)
        question = task["question"] or ""
        claimed = store.claim_task_reply(task_id, user["id"], decision_key)
        if claimed is None:
            raise TaskError(409, "cette tâche n'attend pas de réponse")
        try:
            self._start(user, claimed, text, hermes)
        except HermesError:
            store.release_task_reply(task_id, user["id"], question, old_run)
            raise TaskError(502, "moteur indisponible") from None
        store.add_message(self._conv(user)["id"], "user", text, task_id=task_id, created_at=app.now())
        store.audit(user["id"], "tache_reponse", str(task_id))
        return {"id": task_id, "statut": "en_cours"}

    # --- arrêt ------------------------------------------------------------------
    def stop(self, user, task_id: int) -> dict:
        app, store = self.app, self.app.store
        task = store.task(task_id, user["id"])
        if task is None:
            raise TaskError(404, "tâche inconnue")
        if task["status"] not in ("en_cours", "attend"):
            raise TaskError(409, "tâche déjà terminée")
        hermes = app.hermes_for(user["login"])
        run_id = task["run_id"]
        mission = store.mission_for_run(run_id) if run_id else None
        stopped = False
        if task["status"] == "en_cours" and mission is not None and mission["status"] == "en_cours":
            store.request_stop(mission["id"], user["id"])
            stopped = hermes is not None and bool(hermes.stop(run_id))
            if not stopped or hermes is None:
                raise TaskError(502, "le moteur ne confirme pas la demande d'arrêt")
            self.settle_run(run_id, hermes)
        elif store.finish_task(task_id, user["id"], "arretee", "Arrêtée par l'utilisateur."):
            self._post(user, task, f"⏹ La tâche « {task['title']} » est arrêtée.")
        store.audit(user["id"], "tache_arret", f"{task_id} moteur={stopped}")
        return self.fiche(user, task_id)

    # --- règlement d'une exécution terminée ---------------------------------
    def settle_run(self, run_id: str, hermes: HermesClient) -> bool:
        """Vrai si l'exécution est réglée (ou n'est plus suivie). Idempotent ; faux si le moteur répond « en cours »."""
        app, store = self.app, self.app.store
        mission = store.mission_for_run(run_id)
        if mission is None or mission["task_id"] is None:
            return True
        try:
            state, _usage, output, cost, source = app.usage_status(hermes, run_id)
        except HermesError:
            return False
        if state not in TERMINAL:
            return False
        user_id = mission["user_id"]
        task = store.task_for_run(run_id)
        notice = app.close_run(mission, state, output, cost, source, hermes)
        if task is None or task["user_id"] != user_id or task["status"] != "en_cours":
            return True  # tâche en attente d'une réponse (question posée) ou exécution ancienne
        if state == "completed" and self._reopen_if_plan_incomplete(user_id, task, run_id):
            return True
        if state == "completed" and not output.strip():
            output = self._fallback_summary(mission)
        final = "terminee" if state == "completed" else ("arretee" if state == "cancelled" else "echouee")
        fresh = store.mission(mission["id"])
        reason = fresh["stop_reason"] if fresh else None
        if final == "terminee":
            text = f"✅ La tâche « {task['title']} » est terminée.\n\n{output}".rstrip()
        elif final == "arretee":
            label = {"depassement_plafond": " (plafond de coût par mission)", "plafond_mensuel": " (plafond mensuel)"}
            text = f"⏹ La tâche « {task['title']} » est arrêtée{label.get(reason or '', '')}."
        else:
            text = f"⚠ La tâche « {task['title']} » a échoué."
        if notice:
            text += f"\n\n{notice}"
        if store.finish_task(task["id"], user_id, final, output if final == "terminee" else (reason or ""),
                             run_id=run_id):
            self._post({"id": user_id}, task, text)
            store.audit(user_id, "tache_fin", f"{task['id']} {final}")
        return True

    def _reopen_if_plan_incomplete(self, user_id: int, task, run_id: str) -> bool:
        """Sortie propre du moteur ≠ mission faite : si le plan publié par la tâche n'est pas complet, elle n'est
        jamais « terminée ». Elle passe en attente (mécanisme existant : question + reprise sur réponse) avec le reste
        exact, et aucun message de succès n'est posté. Sans plan publié : comportement inchangé (tâches courtes)."""
        raw = task["progress"]
        if not raw:
            return False
        try:
            stored = json.loads(raw)
            plan = normalize_plan({k: v for k, v in stored.items() if k != 'updated_at'})
        except (TypeError, ValueError, AttributeError):
            return False
        left = [step["label"] for step in plan["steps"] if not step["done"]]
        if not left:
            return False
        done, total = len(plan["steps"]) - len(left), len(plan["steps"])
        shown = ", ".join(left[:4]) + (f" …(+{len(left) - 4})" if len(left) > 4 else "")
        question = f"Plan à {done}/{total}, la tâche n'est pas terminée. Reste : {shown}. Reprendre pour finir ?"
        store = self.app.store
        # L'exécution est finie : on libère le run courant pour que la réponse relance un run neuf (pas de boucle automatique).
        if not store.ask_task(task["id"], user_id, question, "Oui : la tâche reprend sur le reste. Sans réponse : elle reste ouverte, rien n'est perdu.", secrets.token_hex(12)):
            return False
        self._post({"id": user_id}, task, f"⚠️ La tâche « {task['title']} » s'est arrêtée à {done}/{total} : {question}")
        store.audit(user_id, "tache_cloture_refusee", f"{task['id']} {done}/{total} run={run_id}")
        return True

    def _fallback_summary(self, mission) -> str:
        """Résumé de repli quand l'agent n'a rien écrit : outils réellement appelés pendant l'exécution."""
        try:
            tools = self.app.store.mission_tools(mission["id"])
        except Exception:  # noqa: BLE001 - le repli ne doit jamais empêcher de régler la tâche
            tools = []
        text = "Terminée sans compte rendu rédigé par l'agent."
        if tools:
            text += " Étapes : " + ", ".join(f"{name} ×{n}" if n > 1 else name for name, n in tools[:6]) + "."
        return text

    def refresh(self, user) -> None:
        """Règle les tâches ouvertes dont l'exécution est finie (redémarrage, surveillance coupée)."""
        hermes = self.app.hermes_for(user["login"])
        if hermes is None:
            return
        for task in self.app.store.tasks(user["id"], open_only=True):
            if task["status"] == "en_cours" and task["run_id"]:
                self.settle_run(task["run_id"], hermes)

    def _conv(self, user):
        return self.app.store.conversation_for(user["id"])

    def _post(self, user, task, text: str) -> None:
        self.app.store.add_message(self._conv(user)["id"], "assistant", text, task_id=task["id"],
                                   created_at=self.app.now())

    # --- vues -----------------------------------------------------------------
    def view(self, row, cost: float | None = None) -> dict:
        return {"id": row["id"], "titre": row["title"], "condition": row["done_when"], "statut": row["status"],
                "question": row["question"], "origine": row["origin_message_id"],
                "progress": json.loads(row['progress']) if row['progress'] else None,
                "decision": ({'id': row['decision_key'] or 'legacy', 'question': row['question'],
                              'consequences': row['question_context'] or ''}
                             if row['status'] == 'attend' and row['question'] else None),
                "conversation": row["conversation_id"], "debut": row["created_at"], "fin": row["ended_at"],
                "resultat": ((row["result"] or "Terminée sans compte rendu rédigé par l'agent.")
                             if row["status"] == "terminee" else None), "cout": cost}

    def listing(self, user) -> dict:
        store = self.app.store
        rows = store.tasks(user["id"], open_only=True) + store.ended_tasks(user["id"], None, 20)
        return {"tasks": [self.view(r) for r in rows],
                "en_cours": sum(1 for r in rows if r["status"] == "en_cours"),
                "attendent": sum(1 for r in rows if r["status"] == "attend")}

    def comptes_rendus(self, user, before=None, limit: int = 30) -> dict:
        """Comptes rendus du compte : ce que l'agent du compte a produit seul (tâches de fond finies).

        Lecture seule, bornée à `user_id`. Aucun compte rendu = état vide, pas une erreur.
        """
        try:
            before = float(before) if before not in (None, "") else None
        except (TypeError, ValueError):
            before = None
        limit = max(1, min(int(limit), 50))
        rows = self.app.store.ended_tasks(user["id"], before, limit + 1)
        page = rows[:limit]
        items = []
        for r in page:
            if r["status"] == "terminee":
                texte = r["result"] or "Terminée sans compte rendu rédigé par l'agent."
            elif r["status"] == "echouee":
                texte = "La tâche a échoué avant de rendre un résultat."
            else:
                texte = "Tâche arrêtée avant la fin."
            items.append({"cle": f"tache:{r['id']}", "type": "tache", "id": r["id"], "titre": r["title"],
                          "statut": r["status"], "condition": r["done_when"], "ts": r["ended_at"] or r["created_at"],
                          "texte": texte[:30000]})
        nxt = items[-1]["ts"] if len(rows) > limit and items else None
        return {"items": items, "vide": not items and before is None, "suite": nxt}

    def fiche(self, user, task_id: int) -> dict:
        store = self.app.store
        task = store.task(task_id, user["id"])
        if task is None:
            raise TaskError(404, "tâche inconnue")
        total, known, steps = 0.0, False, {}
        hermes = self.app.hermes_for(user["login"])
        for mission in store.task_missions(task_id, user["id"]):
            amount = mission["cost_usd"]
            if amount is None and mission["status"] == "en_cours" and hermes is not None:
                amount = self.app.session_cost(hermes, mission)
            if amount is not None:
                total, known = total + float(amount), True
            for name, count in store.mission_tools(mission["id"]):
                steps[name] = steps.get(name, 0) + count
        view = self.view(task, round(total, 6) if known else None)
        view["cout_source"] = "estimé : jetons × tarif réglable" if known else None
        view["etapes"] = [{"nom": n, "n": c} for n, c in sorted(steps.items(), key=lambda i: (-i[1], i[0]))]
        view["executions"] = task["run_seq"]
        return view
