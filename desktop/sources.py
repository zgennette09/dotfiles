"""Bounded, read-only data collectors for the desktop dashboard."""
from pathlib import Path
import json
import sqlite3
import subprocess
import os
import selectors
import time

HOME = Path.home()
CODEX_HOME = Path(os.environ.get("CODEX_HOME", HOME / ".codex"))
THREAD_LIMIT = 80


def connect(path):
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=1)
    connection.row_factory = sqlite3.Row
    return connection


def read_codex(state_path=None, history_path=None):
    state_path = state_path or CODEX_HOME / "state_5.sqlite"
    history_path = history_path or CODEX_HOME / "thread_history_1.sqlite"
    with connect(state_path) as state:
        rows = state.execute(
            """SELECT id, name, title, cwd, agent_role, agent_nickname, updated_at,
                      created_at, attached_thread_parent_id
               FROM threads WHERE archived=0
               ORDER BY updated_at DESC LIMIT ?""", (THREAD_LIMIT,)).fetchall()
        edges = state.execute(
            "SELECT parent_thread_id, child_thread_id, status FROM thread_spawn_edges"
        ).fetchall()
    by_id = {row["id"]: dict(row) for row in rows}
    # Keep ancestors of visible descendants even when their last activity is old.
    parents = {edge["child_thread_id"]: edge["parent_thread_id"] for edge in edges}
    parents.update({row["id"]: row["attached_thread_parent_id"] for row in rows
                    if row["attached_thread_parent_id"] and row["id"] not in parents})
    missing = set()
    for thread_id in by_id:
        seen = {thread_id}
        parent = parents.get(thread_id)
        while parent and parent not in seen:
            seen.add(parent)
            if parent not in by_id:
                missing.add(parent)
            parent = parents.get(parent)
    if missing:
        with connect(state_path) as state:
            for thread_id in sorted(missing)[:THREAD_LIMIT]:
                row = state.execute(
                    """SELECT id, name, title, cwd, agent_role, agent_nickname, updated_at,
                              created_at, attached_thread_parent_id FROM threads WHERE id=?""",
                    (thread_id,)).fetchone()
                if row:
                    by_id[thread_id] = dict(row)
    try:
        with connect(history_path) as history:
            for thread_id, row in by_id.items():
                turn = history.execute(
                    """SELECT status, started_at, completed_at FROM thread_turns
                       WHERE thread_id=? ORDER BY rollout_ordinal DESC LIMIT 1""",
                    (thread_id,)).fetchone()
                row["turn"] = dict(turn) if turn else None
    except (OSError, sqlite3.Error):
        pass
    tasks = []
    for row in by_id.values():
        turn = row.get("turn") or {}
        raw_status = turn.get("status")
        status = {"completed": "Completed", "interrupted": "Interrupted",
                  "failed": "Failed", "inProgress": "Unverified active"}.get(raw_status, "Unknown")
        tasks.append({
            "id": row["id"], "parent": parents.get(row["id"]),
            "source": "Codex", "title": row["name"] or row["title"] or "Untitled session",
            "role": row["agent_role"] or row["agent_nickname"] or "Session",
            "cwd": row["cwd"] or "", "status": status,
            "updated": row["updated_at"], "started": row["created_at"],
            "turn": turn,
        })
    return tasks


def rpc_requests(requests, timeout=5):
    """Use the existing app-server control socket via the official CLI proxy."""
    initialize = {"id": 0, "method": "initialize", "params": {
        "clientInfo": {"name": "agent-desktop", "title": "Agent Desktop", "version": "1.0.0"},
        "capabilities": {"experimentalApi": True}}}
    results = {}
    try:
        process = subprocess.Popen(["codex", "app-server", "proxy"],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL)
    except OSError:
        return results
    deadline = time.monotonic() + timeout
    buffer = b""
    wanted = {request["id"] for request in requests}

    def send(message):
        process.stdin.write((json.dumps(message) + "\n").encode())
        process.stdin.flush()

    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            send(initialize)
            while time.monotonic() < deadline and not wanted.issubset(results):
                if not selector.select(max(0, deadline - time.monotonic())):
                    break
                chunk = os.read(process.stdout.fileno(), 65536)
                if not chunk:
                    break
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    try:
                        message = json.loads(line)
                    except ValueError:
                        continue
                    if message.get("id") == 0 and "result" in message:
                        send({"method": "initialized"})
                        for request in requests:
                            send(request)
                    elif "id" in message and "result" in message:
                        results[message["id"]] = message["result"]
    except (OSError, BrokenPipeError):
        pass
    finally:
        process.terminate()
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    return results


def apply_live_status(tasks, result):
    by_id = {task["id"]: task for task in tasks}
    for thread in result.get("data", []):
        task = by_id.get(thread.get("id"))
        if not task:
            continue
        state = thread.get("status") or {}
        kind = state.get("type")
        flags = {str(value).lower() for value in state.get("activeFlags", [])}
        if kind == "active":
            task["status"] = "Needs attention" if any(
                "approval" in value or "input" in value for value in flags
            ) else "Running"
        elif kind == "systemError":
            task["status"] = "Failed"
        elif kind in ("idle", "notLoaded") and task["status"] == "Unverified active":
            task["status"] = "Idle" if kind == "idle" else "Unknown"


def quota_rows(result):
    buckets = result.get("rateLimitsByLimitId") or {}
    if not buckets and result.get("rateLimits"):
        buckets = {"codex": result["rateLimits"]}
    rows = []
    for label, bucket in buckets.items():
        for window in ("primary", "secondary"):
            value = bucket.get(window)
            if isinstance(value, dict) and isinstance(value.get("usedPercent"), (int, float)):
                rows.append({
                    "name": bucket.get("limitName") or label,
                    "window": value.get("windowDurationMins"),
                    "used": value["usedPercent"],
                    "reset": value.get("resetsAt"),
                })
    return rows


def collect(include_quota=True):
    errors = []
    try:
        tasks = read_codex()
    except (OSError, sqlite3.Error) as exc:
        tasks = []
        errors.append(f"Codex local history unavailable ({type(exc).__name__})")
    requests = [{"id": 1, "method": "thread/list", "params": {
        "limit": THREAD_LIMIT, "useStateDbOnly": True,
        "sourceKinds": ["cli", "vscode", "exec", "appServer", "subAgent", "unknown"]}}]
    if include_quota:
        requests.append({"id": 2, "method": "account/rateLimits/read"})
    results = rpc_requests(requests)
    if 1 in results:
        apply_live_status(tasks, results[1])
    else:
        errors.append("Live Codex status unavailable; showing recorded turn state")
    from bridge import attach_bridge, read_bridge, read_muse_events
    tasks = attach_bridge(tasks, read_bridge())
    return {"tasks": tasks, "muse_events": read_muse_events(), "quota": quota_rows(results.get(2, {})),
            "quota_available": 2 in results, "live": 1 in results,
            "errors": errors, "updated": time.time()}
