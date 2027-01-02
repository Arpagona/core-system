#!/usr/bin/env python3
"""Mission Control adapter for the native Hermes /goal (objectif persistant).

Reads one JSON object on stdin, writes one JSON object on stdout. Uses the gateway's own
``session.automation`` RPC (the surface the Hermes TUI/Desktop viewers use): Hermes parses the
command, owns the goal state and runs the judge. This adapter never writes session storage and
never runs a goal loop of its own.

ops:
  command  {id, op, arg, last_user}  -> /goal semantics (dispatch_goal_command)
  evaluate {id, op, text}            -> post-turn judge (evaluate_after_turn)
  state    {id, op}                  -> current goal state only

Use Hermes' venv/PYTHONPATH and HERMES_HOME explicitly. Never prints exception details.
"""
import asyncio
import json
import os
import re
import sys
import time

SID_RE = re.compile(r"[A-Za-z0-9_-]{1,100}")
OPS = frozenset({"command", "evaluate", "state"})
MAX_ARG, MAX_TEXT, MAX_LAST = 1200, 8000, 8000
COMMAND_TIMEOUT, STATE_TIMEOUT, EVALUATE_TIMEOUT = 90.0, 45.0, 150.0


def fail(code):
    return {"ok": False, "error": code}


def parse_state(raw):
    """GoalState JSON string (gateway `state`) -> small dict the UI can display, or None."""
    if raw is None:
        return None
    try:
        obj = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    return {
        "goal": str(obj.get("goal") or "")[:600],
        "status": str(obj.get("status") or ""),
        "turns_used": int(obj.get("turns_used") or 0),
        "max_turns": int(obj.get("max_turns") or 0),
        "paused_reason": str(obj.get("paused_reason") or "")[:200],
        "verdict": str(obj.get("last_verdict") or ""),
        "reason": str(obj.get("last_reason") or "")[:300],
        "subgoals": [str(x)[:200] for x in (obj.get("subgoals") or []) if str(x).strip()][:20],
    }


def validate(data):
    if not isinstance(data, dict):
        raise ValueError("expected JSON object")
    op = data.get("op")
    if op not in OPS:
        raise ValueError("invalid operation")
    sid = data.get("id")
    if not isinstance(sid, str) or not SID_RE.fullmatch(sid):
        raise ValueError("invalid session id")
    allowed = {"id", "op"} | ({"arg", "last_user"} if op == "command" else {"text"} if op == "evaluate" else set())
    if set(data) - allowed:
        raise ValueError("unexpected field")
    for key, limit in (("arg", MAX_ARG), ("last_user", MAX_LAST), ("text", MAX_TEXT)):
        if key in data and (not isinstance(data[key], str) or len(data[key]) > limit):
            raise ValueError("invalid field")
    return op


async def _connect(home):
    from hermes_cli.gateway_client import connect_gateway
    from hermes_cli.gateway_runtime import attachable, discover_gateway_endpoint
    owner = await asyncio.to_thread(discover_gateway_endpoint, home)
    if not attachable(owner):
        raise LookupError("gateway unavailable")
    return connect_gateway(endpoint=owner.endpoint)


async def operate(data, home):
    op = validate(data)
    sid = data["id"]
    async with await _connect(home) as gateway:
        # Attach as a viewer without loading the transcript (same path as the live stream).
        await gateway.rpc("session.resume", session_id=sid, omit_messages=True)
        if op == "command":
            timeout = COMMAND_TIMEOUT
            params = {"args": [data.get("arg") or "", data.get("last_user") or ""], "kwargs": {}}
        elif op == "evaluate":
            timeout = EVALUATE_TIMEOUT
            params = {"args": [data.get("text") or ""], "kwargs": {}}
        else:
            timeout = STATE_TIMEOUT
            params = {"args": [], "kwargs": {}}
        call = "command" if op == "command" else "evaluate_after_turn" if op == "evaluate" else "state"
        reply = await gateway.rpc("session.automation", session_id=sid, kind="goal", call=call,
                                  _timeout=timeout, **params)
    if not isinstance(reply, dict):
        raise ValueError("invalid reply")
    state = parse_state(reply.get("state"))
    if reply.get("error"):
        err = reply["error"] if isinstance(reply["error"], dict) else {}
        return fail("goal_error: " + str(err.get("message") or err.get("type") or "")[:160])
    value = reply.get("value")
    if op == "state":
        return {"ok": True, "state": state}
    if op == "command":
        if not isinstance(value, dict):
            return fail("invalid_reply")
        return {"ok": True, "state": state, "output": str(value.get("output") or "")[:2000],
                "prompt": str(value.get("prompt") or "")[:8000] or None,
                "kickoff": bool(value.get("kickoff")), "error": bool(value.get("error"))}
    if not isinstance(value, dict):
        return fail("invalid_reply")
    return {"ok": True, "state": state, "decision": {
        "status": str(value.get("status") or ""), "should_continue": bool(value.get("should_continue")),
        "continuation_prompt": str(value.get("continuation_prompt") or "")[:8000] or None,
        "verdict": str(value.get("verdict") or "")[:40], "reason": str(value.get("reason") or "")[:300],
        "message": str(value.get("message") or "")[:1200]}}


def main():
    started = time.time()
    try:
        raw = sys.stdin.read(16385)
        if len(raw) > 16384:
            raise ValueError("input too large")
        data = json.loads(raw)
        result = asyncio.run(operate(data, os.environ["HERMES_HOME"]))
    except ValueError as exc:
        result = fail("invalid_request: " + str(exc)[:80])
    except LookupError:
        result = fail("gateway_unavailable")
    except TimeoutError:
        result = fail("timeout")
    except Exception as exc:
        # GatewayRPCError carries a bounded reason code (never raw peer diagnostics).
        code = str(exc)[:80] if type(exc).__name__ == "GatewayRPCError" else type(exc).__name__
        result = fail(code)
    result["elapsed"] = round(time.time() - started, 2)
    sys.stdout.write(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
