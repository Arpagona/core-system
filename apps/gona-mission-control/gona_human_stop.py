#!/usr/bin/env python3
"""Arrêt humain atomique et durable d'une carte Kanban.

Une seule transaction SQLite (BEGIN IMMEDIATE) pose l'état `blocked` (ou `triage`
au plafond de récidive) AVANT toute libération de verrou : aucun tick du
dispatcher ne peut voir un état intermédiaire ni relancer la carte. Ensuite
seulement, le worker et tous ses descendants sont tués (scope systemd de la
tâche + arbre /proc), puis l'arrêt est vérifié et tracé.

Usage :
  gona_human_stop.py --board gona --task t_xxx --reason "…" [--by thibaud] [--json]
Code de sortie : 0 arrêt posé et vérifié ; 10 carte déjà terminée ; 1 erreur.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(os.environ.get("GONA_HERMES_REPO") or "/home/thibaud/.openclaw/workspace/hermes-agent")
if REPO.is_dir() and str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from hermes_cli import kanban_db as kb  # noqa: E402


def _db_path(board: str | None) -> Path:
    env = os.environ.get("HERMES_KANBAN_DB")
    if env:
        return Path(env)
    return Path(kb.kanban_db_path(board=board))


def _proc_stat(pid: int) -> dict | None:
    try:
        raw = Path("/proc/%d/stat" % pid).read_text()
    except OSError:
        return None
    # comm peut contenir des espaces/parenthèses : on coupe après le dernier ')'
    r = raw.rfind(")")
    if r < 0:
        return None
    fields = raw[r + 2:].split()
    try:
        return {"state": fields[0], "ppid": int(fields[1]), "pgrp": int(fields[2]), "session": int(fields[3])}
    except (IndexError, ValueError):
        return None


def _alive(pid: int) -> bool:
    st = _proc_stat(pid)
    return bool(st) and st["state"] not in ("Z", "X")


def _descendants(roots: list[int]) -> list[int]:
    try:
        pids = [int(p.name) for p in Path("/proc").iterdir() if p.name.isdigit()]
    except OSError:
        pids = []
    children: dict[int, list[int]] = {}
    for pid in pids:
        st = _proc_stat(pid)
        if st:
            children.setdefault(st["ppid"], []).append(pid)
    out, todo, seen = [], list(roots), set()
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        st = _proc_stat(p)
        if st is None or st["state"] in ("Z", "X"):
            continue
        out.append(p)
        todo.extend(children.get(p, ()))
    return out


def _scope_for(task_id: str, run_id: int | None) -> str | None:
    if run_id is None:
        return None
    return "hermes-worker-kanban-%s-run-%s.scope" % (task_id, run_id)


def _scope_active(unit: str) -> bool:
    try:
        r = subprocess.run(["systemctl", "--user", "show", "-p", "LoadState", "-p", "ActiveState", unit],
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return "LoadState=loaded" in r.stdout and "ActiveState=active" in r.stdout


def kill_tree(pids: list[int], scope: str | None, *, grace: float = 2.0) -> dict:
    """Tue le scope (cgroup, descendants inclus) puis l'arbre /proc restant."""
    me = os.getpid()
    targets = sorted({p for p in _descendants(pids) if p != me and p > 1})
    self_anc = set()
    cur = os.getppid()
    while cur and cur > 1 and cur not in self_anc:
        self_anc.add(cur)
        st = _proc_stat(cur)
        cur = st["ppid"] if st else 0
    targets = [p for p in targets if p not in self_anc]
    scope_used = False
    if scope and _scope_active(scope):
        scope_used = True
        subprocess.run(["systemctl", "--user", "kill", "--signal=SIGTERM", "--kill-whom=all", scope],
                       capture_output=True, text=True, timeout=5)
    for p in targets:
        try:
            os.kill(p, signal.SIGTERM)
        except OSError:
            pass
    deadline = time.time() + grace
    while time.time() < deadline and any(_alive(p) for p in targets):
        time.sleep(0.1)
    survivors = [p for p in targets if _alive(p)]
    if survivors:
        if scope_used:
            subprocess.run(["systemctl", "--user", "kill", "--signal=SIGKILL", "--kill-whom=all", scope],
                           capture_output=True, text=True, timeout=5)
        for p in survivors:
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        time.sleep(0.4)
    return {"targets": targets, "scope": scope, "scope_used": scope_used,
            "survivors": [p for p in targets if _alive(p)]}


def human_stop(db_path: Path | str, task_id: str, reason: str, *, by: str = "thibaud") -> dict:
    conn = sqlite3.connect(str(db_path), timeout=15)
    conn.row_factory = sqlite3.Row
    now = int(time.time())
    try:
        row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            return {"ok": False, "code": "not_found", "task": task_id}
        status = row["status"]
        if status in ("done", "archived"):
            _kill_orphans_after(conn, task_id, row, reason, by)
            return {"ok": False, "code": "already_done", "task": task_id, "status": status}
        # Collecte des PID du run courant avant la transaction (lecture seule).
        pid = row["worker_pid"]
        run_id = row["current_run_id"]
        extra_pids: list[int] = []
        if run_id is not None:
            for ev in conn.execute(
                    "SELECT kind, payload FROM task_events WHERE task_id=? AND run_id=? "
                    "AND kind IN ('spawned','worker_bound') ORDER BY id DESC",
                    (task_id, run_id)):
                try:
                    p = json.loads(ev["payload"] or "{}").get("pid")
                    if p:
                        extra_pids.append(int(p))
                except (ValueError, TypeError):
                    pass
        all_pids = sorted({int(x) for x in ([pid] + extra_pids) if x})
        scope = _scope_for(task_id, int(run_id)) if run_id is not None else None

        idempotent = False
        ev_kind = None
        with kb.write_txn(conn):
            cur_row = conn.execute(
                "SELECT status, block_kind, block_recurrences FROM tasks WHERE id=?", (task_id,)).fetchone()
            status = cur_row["status"]
            if status in ("done", "archived"):
                return {"ok": False, "code": "already_done", "task": task_id, "status": status}
            if status == "blocked" and cur_row["block_kind"] is not None:
                # Déjà bloquée (arrêt idempotent) : l'admission est déjà fermée, on vérifie juste les PID.
                idempotent = True
                new_status = status
            elif status not in ("running", "ready", "todo", "triage", "review", "scheduled"):
                return {"ok": False, "code": "unexpected_status", "task": task_id, "status": status}
            else:
                prev_kind = cur_row["block_kind"]
                prev_rec = int(cur_row["block_recurrences"] or 0)
                recurrences = prev_rec + 1 if prev_kind == "capability" else 1
                # Plafond de récidive : même règle que _route_block (réorientation humaine).
                new_status = "triage" if recurrences >= 2 else "blocked"
                ev_kind = "block_loop_detected" if new_status == "triage" else "blocked"
                updated = conn.execute(
                    "UPDATE tasks SET status=?, block_kind='capability', block_recurrences=?, "
                    "claim_lock=NULL, claim_expires=NULL, worker_pid=NULL, worker_started_at=NULL, "
                    "last_heartbeat_at=NULL, scheduled_until=NULL "
                    "WHERE id=? AND status IN ('running','ready','todo','triage','review','scheduled')",
                    (new_status, recurrences, task_id),
                ).rowcount
                if updated != 1:
                    raise RuntimeError("transition refusée (statut %r)" % status)
                run_id = kb._end_or_synthesize_run(
                    conn, task_id, outcome="blocked", status="blocked",
                    summary=reason, synthesize=True,
                    metadata={"human_stop": True, "by": by, "pids": all_pids, "scope": scope},
                )
                payload = {"reason": reason, "kind": "capability", "recurrences": recurrences,
                           "source_status": status, "human_stop": True, "by": by,
                           "worker_pids": all_pids, "scope": scope, "human_stop_atomic": True}
                if new_status == "triage":
                    payload["limit"] = 2
                kb._append_event(conn, task_id, ev_kind, payload, run_id=run_id)
                kb._append_event(conn, task_id, "human_stop_requested", payload, run_id=run_id)
                blocked = True
        # -- fin de transaction : l'admission est bloquée pour toujours (sauf unblock humain) --
        kill_res = {"targets": [], "scope": scope, "scope_used": False, "survivors": []}
        if all_pids or scope:
            kill_res = kill_tree(all_pids, scope)
        with kb.write_txn(conn):
            kb._append_event(conn, task_id, "human_stop_killed", {
                "by": by, "pids": all_pids, **kill_res, "verified_dead": not kill_res["survivors"],
            }, run_id=run_id)
        final = conn.execute("SELECT status, block_kind, worker_pid FROM tasks WHERE id=?", (task_id,)).fetchone()
        return {"ok": True, "task": task_id, "status": final["status"], "block_kind": final["block_kind"],
                "worker_pid": final["worker_pid"], "pids": all_pids, "scope": scope,
                "killed": kill_res, "verified_dead": not kill_res["survivors"],
                "idempotent": idempotent}
    finally:
        conn.close()


def _kill_orphans_after(conn, task_id, row, reason, by):
    """Carte déjà terminée : ne change pas son état, tue seulement un worker résiduel."""
    pids = [int(row["worker_pid"])] if row["worker_pid"] else []
    if pids and any(_alive(p) for p in pids):
        res = kill_tree(pids, None)
        with kb.write_txn(conn):
            kb._append_event(conn, task_id, "human_stop_killed", {"by": by, "pids": pids, **res})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--board", default="gona")
    ap.add_argument("--task", required=True)
    ap.add_argument("--reason", default="Arrêtée par Thibaud depuis le chat")
    ap.add_argument("--by", default="thibaud")
    ap.add_argument("--db")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        res = human_stop(a.db or _db_path(a.board), a.task, a.reason, by=a.by)
    except Exception as exc:  # remonter un échec clair au CLI
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(res, ensure_ascii=False, default=str))
    if res.get("code") == "already_done":
        return 10
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
