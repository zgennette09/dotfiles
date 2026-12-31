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
QUOTA_CACHE_SECONDS = 120
_quota_cache = (0.0, [], False)


def connect(path):
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=1)
    connection.row_factory = sqlite3.Row
    return connection


def read_codex(state_path=None, history_path=None):
    state_path = state_path or CODEX_HOME / "state_5.sqlite"
    history_path = history_path or CODEX_HOME / "thread_history_1.sqlite"
    with connect(state_path) as state:
        rows = state.execute(
            """SELECT id, name, title, cwd, agent_role, agent_nickname, agent_path, updated_at,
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
                    """SELECT id, name, title, cwd, agent_role, agent_nickname, agent_path, updated_at,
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
    swarm_events = {}
    try:
        with connect(history_path) as history:
            for parent in set(parents.values()) & by_id.keys():
                swarm_events[parent] = read_swarm_events(history, parent)
    except (OSError, sqlite3.Error):
        pass
    latest = {}
    for events in swarm_events.values():
        for event in events:
            child = event["child"]
            if event["kind"] in ("started", "completed") and child not in latest:
                latest[child] = event
    tasks = []
    for row in by_id.values():
        turn = row.get("turn") or {}
        raw_status = turn.get("status")
        status = {"completed": "Completed", "interrupted": "Interrupted",
                  "failed": "Failed", "inProgress": "Unverified active"}.get(raw_status, "Unknown")
        event = latest.get(row["id"])
        if (event and event["kind"] == "completed" and status in ("Unknown", "Unverified active")
                and event["timestamp"] >= (turn.get("started_at") or 0)):
            status = "Completed"
        agent_path = row.get("agent_path") or ""
        path_name = agent_path.rsplit("/", 1)[-1].replace("_", " ").strip()
        title = row["name"] or row["title"]
        if row["id"] in parents and (not title or title == "Untitled session"):
            title = path_name.capitalize() or row["agent_nickname"]
        tasks.append({
            "id": row["id"], "parent": parents.get(row["id"]),
            "source": "Codex", "title": title or "Untitled session", "agent_path": agent_path,
            "role": row["agent_role"] or row["agent_nickname"] or "Session",
            "cwd": row["cwd"] or "", "status": status,
            "updated": row["updated_at"], "started": row["created_at"],
            "turn": turn, "swarm_events": swarm_events.get(row["id"], []),
        })
    return tasks


def rpc_requests(requests, timeout=5, proxy=True):
    """Use the existing app-server control socket via the official CLI proxy."""
    initialize = {"id": 0, "method": "initialize", "params": {
        "clientInfo": {"name": "agent-desktop", "title": "Agent Desktop", "version": "1.0.0"},
        "capabilities": {"experimentalApi": True}}}
    results = {}
    command = ["codex", "app-server", "proxy"] if proxy else ["codex", "app-server", "--listen", "stdio://"]
    try:
        process = subprocess.Popen(command,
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
    global _quota_cache
    errors = []
    history_unavailable = False
    try:
        tasks = read_codex()
    except (OSError, sqlite3.Error) as exc:
        tasks = []
        history_unavailable = True
        errors.append(f"Codex local history unavailable ({type(exc).__name__})")
    requests = [{"id": 1, "method": "thread/list", "params": {
        "limit": THREAD_LIMIT, "useStateDbOnly": True,
        "sourceKinds": ["cli", "vscode", "exec", "appServer", "subAgent", "unknown"]}}]
    quota_stale = time.monotonic() - _quota_cache[0] >= QUOTA_CACHE_SECONDS or not _quota_cache[0]
    if include_quota and quota_stale:
        requests.append({"id": 2, "method": "account/rateLimits/read"})
    socket = CODEX_HOME / "app-server-control/app-server-control.sock"
    results = rpc_requests(requests) if socket.is_socket() else {}
    if 1 in results:
        apply_live_status(tasks, results[1])
    else:
        errors.append("Live Codex status unavailable; showing recorded turn state")
    if include_quota and quota_stale:
        # A short-lived stdio server can read subscription quotas even when the
        # desktop's own app server is private. Do not use it to infer live threads.
        if 2 not in results:
            results.update(rpc_requests([{"id": 2, "method": "account/rateLimits/read"}],
                                        timeout=8, proxy=False))
        if 2 in results:
            _quota_cache = (time.monotonic(), quota_rows(results[2]), True)
        else:
            _quota_cache = (time.monotonic(), _quota_cache[1], False)
    from bridge import attach_bridge, read_bridge, read_muse_events
    tasks = attach_bridge(tasks, read_bridge())
    return {"tasks": tasks, "muse_events": read_muse_events(), "quota": _quota_cache[1],
            "quota_available": _quota_cache[2], "live": 1 in results,
            "errors": errors, "history_unavailable": history_unavailable, "updated": time.time()}


def read_swarm_events(history, thread_id):
    """Read actual Codex subagent lifecycle events; no inference from chat text."""
    rows = history.execute(
        """SELECT created_at_ms, item_json FROM thread_items
           WHERE thread_id=? AND item_type='subAgentActivity'
           ORDER BY rollout_ordinal DESC LIMIT 100""", (thread_id,)).fetchall()
    events = []
    for row in rows:
        try:
            event = json.loads(row["item_json"])
            kind = event.get("kind")
            child = event.get("agentThreadId")
            if kind not in ("started", "interacted", "completed") or not isinstance(child, str):
                continue
            events.append({"timestamp": (row["created_at_ms"] or 0) / 1000,
                           "kind": kind, "child": child})
        except (ValueError, AttributeError, TypeError):
            continue
    return events


def read_activity(thread_id, history_path=None):
    """Extract bounded tool activity and recorded changed paths for one thread."""
    history_path = history_path or CODEX_HOME / "thread_history_1.sqlite"
    try:
        with connect(history_path) as history:
            items = history.execute(
                """SELECT item_type, created_at_ms, item_json FROM thread_items
                   WHERE thread_id=? AND item_type IN ('fileChange','commandExecution',
                   'mcpToolCall','webSearch','collabAgentToolCall','subAgentActivity','agentMessage')
                   ORDER BY rollout_ordinal DESC LIMIT 25""", (thread_id,)).fetchall()
    except (OSError, sqlite3.Error):
        return [], []
    activities = []
    changed = []
    for item in items:
        kind = item["item_type"]
        if kind == "subAgentActivity":
            try:
                event = json.loads(item["item_json"])
                kind = "Subagent " + str(event.get("kind", "activity"))
            except (ValueError, AttributeError):
                pass
        activities.append((item["created_at_ms"] / 1000 if item["created_at_ms"] else None, kind))
        if item["item_type"] == "fileChange":
            try:
                record = json.loads(item["item_json"])
                for change in record.get("changes", []):
                    path = change.get("path")
                    if isinstance(path, str) and path not in changed:
                        changed.append(path[:300])
            except (ValueError, TypeError, AttributeError):
                continue
    return activities, changed
