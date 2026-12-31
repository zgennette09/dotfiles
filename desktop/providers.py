"""Explicit provider selection and conservative subscription-only fallback."""
import json
import time
from antigravity import subscription_env

FRESH_SECONDS = 180


def fresh(timestamp, now):
    return isinstance(timestamp, (int, float)) and 0 <= now - timestamp <= FRESH_SECONDS


def choose_provider(requested="auto", snapshot=None, now=None):
    if requested in ("codex", "antigravity"):
        return requested
    if requested != "auto":
        raise ValueError("Unknown agent provider")
    snapshot = snapshot or {}
    now = time.time() if now is None else now
    if not snapshot.get("quota_available") or not fresh(snapshot.get("quota_checked_at"), now):
        return "codex"
    exhausted = any(
        row.get("limit_id", row.get("name")) == "codex"
        and isinstance(row.get("used"), (int, float)) and row["used"] >= 100
        and (row.get("reset") is None or row["reset"] > now)
        for row in snapshot.get("quota", [])
    )
    if not exhausted:
        return "codex"
    agy = snapshot.get("antigravity") or {}
    if not agy.get("installed") or not agy.get("quotaAvailable") or not fresh(agy.get("quotaCheckedAt"), now):
        return "codex"
    groups = {}
    for row in agy.get("quota", []):
        groups.setdefault(row.get("name"), []).append(row)
    usable = any(all(
        isinstance(row.get("remaining"), (int, float)) and row["remaining"] > 0
        and (not row.get("reset") or row["reset"] > now)
        for row in rows
    ) for rows in groups.values())
    return "antigravity" if usable else "codex"


def antigravity_command(*, diagnostic=None, session=None, sessions=False):
    """Use the signed-in subscription and session-scoped credit opt-out."""
    settings = {"useG1Credits": False, "notifications": True}
    args = ["agy"]
    if diagnostic:
        # Plan mode and sandbox keep the diagnostic focused on investigation.
        settings["toolPermission"] = "request-review"
        args += ["--sandbox", "--mode", "plan", "--prompt-interactive", diagnostic]
    elif session:
        args += ["--conversation", session]
    args += ["--settings", json.dumps(settings, separators=(",", ":"))]
    if sessions:
        args.append("agentview")
    return args
