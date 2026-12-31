"""Read the existing Muse bridge task ledger and opt-in completion receipts."""
import json
from pathlib import Path
import re
import urllib.request
import urllib.error

HOME = Path.home()
BRIDGE_TASKS = HOME / ".local/share/agent-bridge/tasks"
MUSE_EVENTS = HOME / ".local/share/codex-notify/events.jsonl"
BRIDGE_CONFIG = HOME / ".config/agent-bridge/config.json"


def bridge_status(task_id, config_path=None):
    """Use the existing authentication only against the user's loopback service."""
    try:
        config = json.loads((config_path or BRIDGE_CONFIG).read_text())
        if config.get("bind") not in ("127.0.0.1", "localhost"):
            return None
        if not re.fullmatch(r"[0-9a-f]{16}", task_id):
            return None
        token = Path(config["token_file"]).expanduser().read_text().strip()
        if not token:
            return None
        payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "task_status", "arguments": {"task_id": task_id}}}
        request = urllib.request.Request(
            f"http://127.0.0.1:{int(config['port'])}/mcp",
            data=json.dumps(payload).encode(), headers={
                "Content-Type": "application/json", "Authorization": f"Bearer {token}"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=0.7) as response:
            result = json.loads(response.read(131072)).get("result", {})
        if result.get("isError"):
            return None
        return result.get("structuredContent", {}).get("status")
    except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError):
        return None


def associated_thread(path):
    """Inspect only the initial structured thread identifier, never chat content."""
    try:
        with path.open("rb") as stream:
            for line in stream.read(65536).splitlines():
                try:
                    event = json.loads(line)
                except (ValueError, UnicodeError):
                    continue
                if isinstance(event, dict) and event.get("type") == "thread.started":
                    thread_id = event.get("thread_id")
                    if isinstance(thread_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", thread_id):
                        return thread_id
    except OSError:
        pass
    return None


def read_bridge(tasks_dir=None, live=True):
    tasks_dir = tasks_dir or BRIDGE_TASKS
    entries = []
    for path in tasks_dir.glob("*/meta.json"):
        try:
            record = json.loads(path.read_text())
            if not isinstance(record.get("task_id"), str) or record["task_id"] != path.parent.name:
                continue
            entries.append((path, record))
        except (OSError, ValueError):
            continue
    entries.sort(key=lambda item: item[1].get("finished_at") or item[1].get("started_at") or 0, reverse=True)
    tasks = []
    checked = 0
    for path, record in entries[:40]:
        task_id = record["task_id"]
        state = record.get("status")
        if live and state == "running" and checked < 2:
            verified = bridge_status(task_id)
            checked += 1
            if verified == "running":
                status = "Running"
            else:
                status = bridge_display_status(verified or state)
        else:
            status = bridge_display_status(state)
        tool = str(record.get("tool", "Agent"))
        task = {
            "id": "bridge:" + task_id, "parent": None, "source": "Muse bridge", "provider": "Antigravity" if tool == "antigravity" else "Codex",
            "title": f"{tool.capitalize()} delegation · {task_id[:7]}", "role": tool,
            "status": status, "cwd": record.get("cwd") or "",
            "started": record.get("started_at") or 0,
            "updated": record.get("finished_at") or record.get("started_at") or 0,
            "session_id": associated_thread(path.parent / "stdout.log") if tool == "codex" else None,
        }
        tasks.append(task)
    return tasks


def bridge_display_status(state):
    return {"running": "Unverified active", "done": "Completed", "failed": "Failed",
            "cancelled": "Cancelled", "timeout": "Timed out"}.get(
        state, "Interrupted" if isinstance(state, str) and state.startswith("interrupted") else "Unknown")


def attach_bridge(codex_tasks, bridge_tasks):
    by_id = {task["id"]: task for task in codex_tasks}
    for task in bridge_tasks:
        child = by_id.get(task.get("session_id"))
        if child and not child.get("parent"):
            child["parent"] = task["id"]
    return codex_tasks + bridge_tasks


def read_muse_events(path=None):
    path = path or MUSE_EVENTS
    try:
        with path.open("rb") as stream:
            stream.seek(0, 2)
            end = stream.tell()
            stream.seek(max(0, end - 65536))
            lines = stream.read().splitlines()
    except OSError:
        return []
    events = []
    for line in lines:
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if isinstance(event, dict) and event.get("type") == "notify-muse":
            events.append({key: str(event.get(key, ""))[:600]
                           for key in ("ts", "summary", "needs_zack")})
    return events[-30:][::-1]
