"""One lightweight, shell-owned stream for both Caelestia agent surfaces."""
import json
import sys
import time

from sources import collect
from snapshot_cache import write_snapshot

WAITING = {"Waiting for approval", "Waiting for input", "Waiting for approval + input", "Needs attention"}
ATTENTION = WAITING | {"Running", "Unverified active"}
POLL_SECONDS = 4


def status_snapshot(data):
    tasks = data["tasks"]
    by_id = {task["id"]: task for task in tasks}
    groups = {}
    for task in tasks:
        root = task
        seen = {task["id"]}
        while root.get("parent") in by_id and root["parent"] not in seen:
            root = by_id[root["parent"]]
            seen.add(root["id"])
        groups.setdefault(root["id"], []).append(task)

    def row(task):
        return {
            "id": task["id"], "parent": task.get("parent"),
            "title": str(task.get("title") or task.get("role") or "Session")[:120],
            "role": str(task.get("role") or task.get("source") or "Agent")[:60],
            "status": "Recorded active" if task["status"] == "Unverified active" else task["status"],
            "source": task.get("source") or "Codex", "live": bool(task.get("live_owner")),
        }

    ordered = []
    for root_id, members in groups.items():
        root = by_id[root_id]
        priority = max((3 if member["status"] in WAITING else
                        2 if member["status"] == "Running" else
                        1 if member["status"] == "Unverified active" else 0)
                       for member in members)
        children = [member for member in members if member["id"] != root_id]
        children.sort(key=lambda member: (member["status"] not in ATTENTION,
                                           -(member.get("updated") or 0)))
        ordered.append({
            "root": row(root), "children": [row(child) for child in children[:8]],
            "childCount": len(children), "priority": priority,
            "updated": max(member.get("updated") or 0 for member in members),
        })
    ordered.sort(key=lambda group: (-group["priority"], -group["updated"]))
    for group in ordered:
        group.pop("updated")
        group.pop("priority")
    agy = data.get("antigravity", {})
    return {
        "connected": bool(data.get("live")),
        "historyAvailable": not bool(data.get("history_unavailable")),
        "running": sum(task["status"] == "Running" for task in tasks),
        "waiting": sum(task["status"] in WAITING for task in tasks),
        "recorded": sum(task["status"] == "Unverified active" for task in tasks),
        "groups": ordered[:8],
        "quota": data.get("quota", [])[:4] + agy.get("quota", [])[:4],
        "agyInstalled": agy.get("installed", False),
        "agyQuotaAvailable": agy.get("quotaAvailable", False),
        "agySessionsAvailable": agy.get("sessionsAvailable", False),
        "preferredProvider": data.get("preferred_provider", "codex"),
        "quotaAvailable": data.get("quota_available", False),
    }


def stream(full=False):
    """No model turns, daemon startup or separate renderer; one JSON line per poll."""
    while True:
        started = time.monotonic()
        try:
            snapshot = collect(allow_quota_fallback=False)
            if full:
                data = snapshot
            else:
                try:
                    write_snapshot(snapshot)
                except (OSError, ValueError):
                    pass  # Shell status stays available even if caching fails.
                data = status_snapshot(snapshot)
            print(json.dumps(data, ensure_ascii=True, separators=(",", ":")), flush=True)
        except (BrokenPipeError, KeyboardInterrupt):
            return
        except Exception:
            print(json.dumps({"error": "Agent status unavailable"}), flush=True)
        time.sleep(max(0.25, POLL_SECONDS - (time.monotonic() - started)))


if __name__ == "__main__":
    if "--once" in sys.argv:
        print(json.dumps(status_snapshot(collect(allow_quota_fallback=False))))
    else:
        stream()
