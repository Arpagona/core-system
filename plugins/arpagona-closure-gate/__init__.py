"""Garde de clôture des missions planifiées (Kanban Hermès).

Problème corrigé : un worker pouvait appeler `kanban_complete` alors que son dernier plan MC_PLAN_V1 n'était
fait qu'à 4/6, ou à 6/6 sans aucune preuve, et la carte passait « terminée » (badge, notification de succès).

Principe : un véto déterministe, posé AVANT la transition (hook officiel `pre_tool_call`, qui est l'interface
d'extension d'Hermès : aucune modification du code amont). Aucune écriture d'état sur la carte quand la
clôture est refusée : elle reste `running`, l'action restante est dite au worker et tracée dans un événement
`completion_blocked_plan` (même famille que `completion_blocked_empty_result`). Aucun événement `completed`
n'existe donc : ni badge de succès ni notification de succès, quel que soit le lecteur (Mission Control,
notifier Telegram, reçu).

Le garde ne coche JAMAIS rien : l'état des étapes vient du dernier plan que le worker a lui-même publié, et les
preuves viennent du worker (`metadata.proofs`). Le garde vérifie ce qui est vérifiable (fichier réellement écrit
pendant ce run, carte ou commentaire existants, événement du run, forme d'un commit ou d'une URL) et refuse le
reste. Pas de filtre de mots sur le résumé.

Compatibilité : une carte sans plan et dont le brief ne cite pas MC_PLAN_V1 passe sans contrôle (cartes
anciennes, cron, cartes manuelles).
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Optional

__version__ = "0.2.0"
logger = logging.getLogger(__name__)

PLAN_MARK = "MC_PLAN_V1 "
PLAN_NOTE_MAX = 10000
GATED_TOOL = "kanban_complete"
EVENT_KIND = "completion_blocked_plan"
ESCALATE_AFTER = 3          # refus du même run avant le message « ne réessaie plus, bloque ou demande une revue »
TEXT_PROOF_MIN = 40
NOT_EVIDENCE_EVENTS = ("worker_result", "worker_bound", "claimed", "spawned", "completed", "heartbeat", "owner_admitted",
                       EVENT_KIND)
HEX_RE = re.compile(r"[0-9a-f]{7,40}")
URL_RE = re.compile(r"https?://[^\s/]+\.[^\s/]+\S*")
TASK_RE = re.compile(r"t_[0-9a-f]{8,32}")
REQ_EVENT = "requirement_declared"      # registre ajouté seulement : un plan ultérieur ne peut pas retirer une exigence
REQ_BODY_RE = re.compile(r"(?im)^\s*(?:[-*]\s*)?EXIGENCE\s+(E\d{1,3})\s*[:：]\s*(\S.*)$")
REQ_TAG_RE = re.compile(r"\[(E\d{1,3})\]")


# -- plan (même contrat que task_progress.normalize_plan de Mission Control) -----------------------------------------
def normalize_plan(value: Any) -> dict:
    if not isinstance(value, dict) or set(value) - {"steps", "next"}:
        raise ValueError("Plan invalide")
    steps = value.get("steps")
    next_action = value.get("next", "")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 16:
        raise ValueError("Le plan doit contenir 1 à 16 étapes")
    if not isinstance(next_action, str) or len(next_action) > 400:
        raise ValueError("Prochaine action trop longue ou invalide")
    out, labels = [], set()
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"label", "done"}:
            raise ValueError("Étape invalide")
        label = step["label"]
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= 160 or type(step["done"]) is not bool:
            raise ValueError("Étape invalide")
        label = label.strip()
        if label.casefold() in labels:
            raise ValueError("Étape répétée")
        labels.add(label.casefold())
        out.append({"label": label, "done": step["done"]})
    return {"steps": out, "next": next_action.strip()}


def _json(raw: Any) -> Any:
    try:
        return json.loads(raw) if isinstance(raw, (str, bytes)) else raw
    except ValueError:
        return None


def latest_plan(conn: sqlite3.Connection, task_id: str) -> Optional[dict]:
    """Dernier plan valide de la carte (tous runs), comme Mission Control : {steps, next, run_id, event_id, at}."""
    for row in conn.execute("SELECT id, run_id, payload, created_at FROM task_events WHERE task_id=? AND kind='heartbeat' "
                            "ORDER BY id DESC", (task_id,)):
        payload = _json(row[2])
        note = payload.get("note") if isinstance(payload, dict) else None
        if not isinstance(note, str) or not note.startswith(PLAN_MARK) or len(note) > PLAN_NOTE_MAX:
            continue
        try:
            plan = normalize_plan(json.loads(note[len(PLAN_MARK):]))
        except (TypeError, ValueError):
            continue
        return dict(plan, run_id=row[1], event_id=row[0], at=row[3])
    return None


def is_planned(conn: sqlite3.Connection, task_id: str, plan: Optional[dict]) -> bool:
    """Mission planifiée : un plan existe, ou le brief impose le contrat MC_PLAN_V1 (carte lancée depuis le chat)."""
    if plan is not None or requirement_ledger(conn, task_id):
        return True
    row = conn.execute("SELECT body FROM tasks WHERE id=?", (task_id,)).fetchone()
    return bool(row and PLAN_MARK.strip() in str(row[0] or ""))


# -- preuves -----------------------------------------------------------------------------------------------------------
def _norm_step(step: Any, plan: dict) -> Optional[int]:
    if type(step) is int and 1 <= step <= len(plan["steps"]):
        return step - 1
    if isinstance(step, str):
        wanted = step.strip().casefold()
        for i, s in enumerate(plan["steps"]):
            if s["label"].casefold() == wanted:
                return i
    return None


def _check_ref(conn: sqlite3.Connection, ref: Any, *, task_id: str, run_id: Optional[int], run_started: Optional[float],
               label: str) -> Optional[str]:
    """None si la référence est une preuve acceptable, sinon la raison du refus."""
    if not isinstance(ref, str) or ":" not in ref:
        return "référence illisible (forme attendue « type:valeur »)"
    kind, _, value = ref.partition(":")
    kind, value = kind.strip().lower(), value.strip()
    if not value:
        return "référence vide"
    if kind == "file":
        p = Path(value).expanduser()
        if not p.is_absolute():
            return "chemin non absolu : " + value[:80]
        try:
            st = p.stat()
        except OSError:
            return "fichier introuvable : " + value[:80]
        if not p.is_file() or st.st_size <= 0:
            return "fichier vide ou non régulier : " + value[:80]
        if run_started is not None and st.st_mtime + 2 < run_started:
            return "fichier antérieur à ce run (rien n'a été produit pour cette étape) : " + value[:80]
        return None
    if kind == "commit":
        return None if HEX_RE.fullmatch(value.lower()) else "empreinte de commit invalide : " + value[:40]
    if kind == "url":
        return None if URL_RE.fullmatch(value) else "URL invalide : " + value[:80]
    if kind == "card":
        if not TASK_RE.fullmatch(value) or value == task_id:
            return "carte invalide : " + value[:40]
        return None if conn.execute("SELECT 1 FROM tasks WHERE id=?", (value,)).fetchone() else "carte inconnue : " + value
    if kind == "comment":
        if not value.isdigit():
            return "numéro de commentaire invalide"
        ok = conn.execute("SELECT 1 FROM task_comments WHERE id=? AND task_id=?", (int(value), task_id)).fetchone()
        return None if ok else "commentaire inconnu sur cette carte : " + value
    if kind == "event":
        if not value.isdigit():
            return "numéro d'événement invalide"
        row = conn.execute("SELECT kind, run_id FROM task_events WHERE id=? AND task_id=?", (int(value), task_id)).fetchone()
        if not row:
            return "événement inconnu sur cette carte : " + value
        if row[0] in NOT_EVIDENCE_EVENTS:
            return "un événement « %s » n'est pas une preuve (sortie 0 et battements ne prouvent rien)" % row[0]
        if run_id is not None and row[1] != run_id:
            return "événement d'un autre run : " + value
        return None
    if kind == "text":
        if len(value) < TEXT_PROOF_MIN:
            return "constat trop court (%d car. minimum) : décris ce qui a été observé" % TEXT_PROOF_MIN
        if value.casefold() == label.casefold():
            return "le constat répète le libellé de l'étape"
        return None
    return "type de preuve inconnu « %s » (file, commit, url, card, comment, event, text)" % kind[:20]


def check_proofs(conn: sqlite3.Connection, plan: dict, metadata: Any, *, task_id: str, run_id: Optional[int],
                 run_started: Optional[float]) -> list[str]:
    """Une ligne par défaut : étape sans preuve, ou preuve refusée. Liste vide = dossier complet."""
    proofs = metadata.get("proofs") if isinstance(metadata, dict) else None
    by_step: dict[int, list] = {}
    problems: list[str] = []
    if isinstance(proofs, list):
        for item in proofs:
            idx = _norm_step(item.get("step") if isinstance(item, dict) else None, plan)
            refs = item.get("refs") if isinstance(item, dict) else None
            if idx is None or not isinstance(refs, list):
                problems.append("entrée de preuve illisible : %s" % str(item)[:80])
                continue
            by_step.setdefault(idx, []).extend(refs)
    seen_text: dict[str, int] = {}
    for i, step in enumerate(plan["steps"]):
        refs = by_step.get(i) or []
        if not refs:
            problems.append("étape %d « %s » : aucune preuve" % (i + 1, step["label"]))
            continue
        accepted = 0
        for ref in refs:
            why = _check_ref(conn, ref, task_id=task_id, run_id=run_id, run_started=run_started, label=step["label"])
            if why is None and isinstance(ref, str) and ref.lower().startswith("text:"):
                key = ref.partition(":")[2].strip().casefold()
                if seen_text.setdefault(key, i) != i:
                    why = "le même constat sert déjà de preuve à l'étape %d" % (seen_text[key] + 1)
            if why is None:
                accepted += 1
            else:
                problems.append("étape %d « %s » : %s" % (i + 1, step["label"], why))
        if not accepted and not any(p.startswith("étape %d " % (i + 1)) for p in problems):
            problems.append("étape %d « %s » : aucune preuve acceptable" % (i + 1, step["label"]))
    return problems


# -- exigences obligatoires d'origine ----------------------------------------------------------------------------------
def body_requirements(conn: sqlite3.Connection, task_id: str) -> dict[str, str]:
    row = conn.execute("SELECT body FROM tasks WHERE id=?", (task_id,)).fetchone()
    return {m.group(1).upper(): m.group(2).strip()[:300] for m in REQ_BODY_RE.finditer(str(row[0] or "") if row else "")}


def requirement_ledger(conn: sqlite3.Connection, task_id: str) -> dict[str, str]:
    """Exigences obligatoires = lignes « EXIGENCE E1 : … » du brief ET événements `requirement_declared`. Union : modifier le brief
    ou republier un plan ne retire rien, car le registre d'événements est ajouté seulement (voir sync_ledger)."""
    out = dict(body_requirements(conn, task_id))
    for (raw,) in conn.execute("SELECT payload FROM task_events WHERE task_id=? AND kind=? ORDER BY id", (task_id, REQ_EVENT)):
        p = _json(raw)
        if isinstance(p, dict) and re.fullmatch(r"E\d{1,3}", str(p.get("id", ""))) and str(p.get("text", "")).strip():
            out.setdefault(p["id"], str(p["text"]).strip()[:300])
    return out


def sync_ledger(conn: sqlite3.Connection, task_id: str, run_id: Optional[int]) -> None:
    """Fige dans le registre (événements) les exigences encore seulement présentes dans le brief. Idempotent : rejeu = aucun doublon."""
    known = {}
    for (raw,) in conn.execute("SELECT payload FROM task_events WHERE task_id=? AND kind=?", (task_id, REQ_EVENT)):
        p = _json(raw)
        if isinstance(p, dict):
            known[p.get("id")] = p
    missing = {k: v for k, v in body_requirements(conn, task_id).items() if k not in known}
    if not missing:
        return
    from hermes_cli import kanban_db as kb
    with kb.write_txn(conn):
        for k, v in missing.items():
            kb._append_event(conn, task_id, REQ_EVENT, {"id": k, "text": v}, run_id=run_id)


def check_requirements(plan: dict, ledger: dict[str, str], metadata: Any) -> Optional[dict]:
    """Refuse si une exigence d'origine n'a pas d'étape faite qui la porte (étiquette [E1] dans le libellé) ou si une épreuve est différée."""
    if not ledger:
        return None
    tagged: dict[str, list] = {}
    for st in plan["steps"]:
        for tag in set(REQ_TAG_RE.findall(st["label"].upper())):
            tagged.setdefault(tag, []).append(st)
    dropped = [k for k in sorted(ledger, key=lambda x: int(x[1:])) if k not in tagged]
    not_done = [k for k in sorted(ledger, key=lambda x: int(x[1:])) if k in tagged and not any(s["done"] for s in tagged[k])]
    deferred = []
    for key in ("deferred", "differe", "deferred_proofs"):
        v = metadata.get(key) if isinstance(metadata, dict) else None
        if isinstance(v, list):
            deferred += [str(x).strip() for x in v if str(x).strip()]
        elif isinstance(v, str) and v.strip():
            deferred.append(v.strip())
    if dropped:
        return {"code": "requirement_dropped", "remaining": ["%s : %s" % (k, ledger[k]) for k in dropped],
                "lines": ["Exigences obligatoires d'origine absentes du plan (aucune étape ne porte leur étiquette) :"] + ["- %s : %s" % (k, ledger[k][:160]) for k in dropped],
                "action": "Republie un plan qui porte CHAQUE exigence : une étape dont le libellé contient son étiquette, ex. « [E1] … », cochée seulement après l'épreuve, avec sa preuve. Une exigence ne se retire pas en réécrivant le plan."}
    if not_done:
        return {"code": "requirement_unproven", "remaining": ["%s : %s" % (k, ledger[k]) for k in not_done],
                "lines": ["Exigences obligatoires non faites :"] + ["- %s : %s" % (k, ledger[k][:160]) for k in not_done],
                "action": "Fais l'épreuve demandée, coche l'étape qui porte l'exigence et joins sa preuve ; sinon kanban_block / kanban_request_review avec l'état exact."}
    if deferred:
        return {"code": "deferred_proof", "remaining": deferred[:16],
                "lines": ["Une épreuve obligatoire est différée ou manquante, la clôture est refusée :"] + ["- %s" % x[:160] for x in deferred[:16]],
                "action": "Une épreuve différée n'est pas une épreuve faite : exécute-la, ou ne clos pas (kanban_block avec l'événement attendu, ou reprise planifiée)."}
    return None


# -- verdict -----------------------------------------------------------------------------------------------------------
def evaluate(conn: sqlite3.Connection, task_id: str, *, run_id: Optional[int], owns_run: bool, metadata: Any) -> dict:
    """{'ok': bool, 'code': str, 'lines': [...], 'done': int, 'total': int, 'remaining': [...]}.

    `owns_run` : l'appelant est le worker du run courant (exige plan du bon run + preuves). Sinon (reviewer qui
    approuve, orchestrateur) : le dernier plan, quel que soit son run, doit être complet ; preuves non exigées.
    """
    row = conn.execute("SELECT status, current_run_id FROM tasks WHERE id=?", (task_id,)).fetchone()
    if row is None:
        return {"ok": True, "code": "unknown_task", "lines": [], "done": 0, "total": 0, "remaining": []}
    plan = latest_plan(conn, task_id)
    if not is_planned(conn, task_id, plan):
        return {"ok": True, "code": "not_planned", "lines": [], "done": 0, "total": 0, "remaining": []}
    if plan is None:
        return {"ok": False, "code": "no_plan", "done": 0, "total": 0, "remaining": [],
                "lines": ["Cette carte impose un plan MC_PLAN_V1 et tu n'en as publié aucun."],
                "action": "Publie le plan complet avec kanban_heartbeat(note='MC_PLAN_V1 {...}'), coche seulement ce qui est vérifié."}
    done = sum(1 for s in plan["steps"] if s["done"])
    total = len(plan["steps"])
    remaining = [s["label"] for s in plan["steps"] if not s["done"]]
    verdict = {"done": done, "total": total, "remaining": remaining}
    if owns_run and run_id is not None and plan["run_id"] != run_id:
        return dict(verdict, ok=False, code="stale_plan",
                    lines=["Le dernier plan publié (%d/%d) date d'un autre run (%s), pas de celui-ci (%s)."
                           % (done, total, plan["run_id"], run_id)],
                    action="Republie le plan COMPLET de ce run avec kanban_heartbeat(note='MC_PLAN_V1 {...}'), en ne cochant que ce que tu as vérifié dans ce run.")
    req = check_requirements(plan, requirement_ledger(conn, task_id), metadata)
    if req:
        return dict(verdict, ok=False, **{**req, "remaining": req["remaining"] + remaining})
    if remaining:
        return dict(verdict, ok=False, code="plan_incomplete",
                    lines=["Plan à %d/%d. Étapes non faites :" % (done, total)] + ["- %s" % r for r in remaining],
                    action="Fais ces étapes puis republie le plan complet ; sinon kanban_block(kind='needs_input') ou "
                           "kanban_request_review avec l'état exact. Ne coche pas une étape que tu n'as pas faite.")
    declared = metadata.get("remaining") if isinstance(metadata, dict) else None
    if isinstance(declared, list) and any(str(x).strip() for x in declared):
        return dict(verdict, ok=False, code="declared_remaining", remaining=[str(x).strip() for x in declared if str(x).strip()],
                    lines=["Tu déclares toi-même un reste dans metadata.remaining :"] + ["- %s" % str(x).strip()[:160] for x in declared if str(x).strip()],
                    action="Termine ce reste, ou ne clos pas : kanban_block / kanban_request_review.")
    if owns_run:
        started = None
        if run_id is not None:
            r = conn.execute("SELECT started_at FROM task_runs WHERE id=?", (run_id,)).fetchone()
            started = r[0] if r else None
        problems = check_proofs(conn, plan, metadata, task_id=task_id, run_id=run_id, run_started=started)
        if problems:
            return dict(verdict, ok=False, code="proof_missing", lines=["Plan à %d/%d mais preuves insuffisantes :" % (done, total)] + ["- " + p for p in problems],
                        action="Joins metadata.proofs = [{\"step\": 1, \"refs\": [\"file:/chemin/absolu\", \"commit:abc1234\", \"url:https://…\", "
                               "\"card:t_…\", \"comment:12\", \"event:34\", \"text:constat observé (40 car. min)\"]}, …] pour CHAQUE étape, puis rappelle kanban_complete.")
    return dict(verdict, ok=True, code="ok", lines=[])


def refusal_message(verdict: dict, refusals: int) -> str:
    head = "Clôture refusée par la garde de plan (%s). Rien n'a changé : la carte reste en cours, aucune notification de succès." % verdict["code"]
    body = "\n".join(verdict.get("lines", []))
    tail = verdict.get("action", "")
    if refusals >= ESCALATE_AFTER:
        tail += ("\nRefus n°%d sur ce run : ne réessaie pas sans changement réel. Si l'étape est hors de ta portée : "
                 "kanban_block(kind='needs_input', reason=…) en listant le reste, ou kanban_request_review." % refusals)
    return "\n".join(x for x in (head, body, "Action : " + tail if tail else "") if x)


# -- branchement Hermès ------------------------------------------------------------------------------------------------
def _connect(board: Optional[str]):
    from hermes_cli import kanban_db_connect as kbc
    return kbc.connect(board=board)


def _owned_task() -> str:
    try:
        from agent.delegation_context import owned_kanban_task
        return owned_kanban_task()
    except Exception:  # pragma: no cover - installation sans le module
        return (os.environ.get("HERMES_KANBAN_TASK") or "").strip()


def _record_refusal(conn: sqlite3.Connection, task_id: str, run_id: Optional[int], verdict: dict) -> int:
    """Trace le refus (événement auditable) et renvoie le nombre de refus de ce run, celui-ci compris."""
    payload = {"code": verdict["code"], "done": verdict["done"], "total": verdict["total"], "remaining": verdict["remaining"][:16],
               "problems": [l[:200] for l in verdict["lines"][:16]]}
    try:
        from hermes_cli import kanban_db as kb
        with kb.write_txn(conn):
            kb._append_event(conn, task_id, EVENT_KIND, payload, run_id=run_id)
    except Exception:
        logger.warning("closure-gate: événement de refus non écrit", exc_info=True)
    return conn.execute("SELECT COUNT(*) FROM task_events WHERE task_id=? AND kind=? AND run_id IS ?", (task_id, EVENT_KIND, run_id)).fetchone()[0]


def pre_tool_call(tool_name: str = "", args: Optional[dict] = None, **_: Any) -> Optional[dict]:
    if tool_name != GATED_TOOL:
        return None
    args = args if isinstance(args, dict) else {}
    own = _owned_task()
    tid = str(args.get("task_id") or own or "").strip()
    if not tid:
        return None
    try:
        run_id = None
        owns = bool(own) and own == tid
        if owns:
            raw = os.environ.get("HERMES_KANBAN_RUN_ID")
            run_id = int(raw) if raw and raw.isdigit() else None
        conn = _connect(args.get("board"))
        try:
            try:
                sync_ledger(conn, tid, run_id)
            except Exception:
                logger.warning("closure-gate: registre d'exigences non figé", exc_info=True)
            verdict = evaluate(conn, tid, run_id=run_id, owns_run=owns, metadata=_merged_metadata(args))
            if verdict["ok"]:
                return None
            n = _record_refusal(conn, tid, run_id, verdict)
        finally:
            conn.close()
        return {"action": "block", "message": refusal_message(verdict, n)}
    except Exception:
        # Un défaut du garde ne doit pas figer toute clôture : l'erreur est journalisée, jamais silencieuse.
        logger.error("closure-gate: évaluation impossible pour %s", tid, exc_info=True)
        return None


def _merged_metadata(args: dict) -> dict:
    meta = dict(args.get("metadata")) if isinstance(args.get("metadata"), dict) else {}
    return meta


def register(ctx: Any) -> None:
    ctx.register_hook("pre_tool_call", pre_tool_call)
    logger.info("arpagona-closure-gate v%s chargé", __version__)


__all__ = ["requirement_ledger", "check_requirements", "sync_ledger", "register", "pre_tool_call", "evaluate", "latest_plan", "check_proofs", "normalize_plan", "refusal_message", "__version__"]
