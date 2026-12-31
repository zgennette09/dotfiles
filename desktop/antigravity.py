"""Antigravity subscription and saved-session metadata via its supported CLI."""
import atexit
from datetime import datetime
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time

QUOTA_INTERVAL = 120
SESSION_INTERVAL = 30
TIMEOUT = 12
MAX_OUTPUT = 1024 * 1024
API_KEYS = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GENERATIVE_AI_API_KEY")
SESSION_ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
CONVERSATION_ROW = re.compile(
    r"^\s*(?P<id>[0-9a-fA-F-]{36})\s+.+?\s+(?P<modified>\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})"
    r"\s+(?P<status>\S+)\s+(?P<title>.*)$"
)


def subscription_env():
    env = os.environ.copy()
    for key in API_KEYS:
        env.pop(key, None)
    return env


def parse_quota(data):
    if data.get("status") != "SUCCESS":
        return []
    command = data.get("command") or {}
    if command.get("name") != "usage":
        return []
    rows = []
    for group in (command.get("data") or {}).get("groups", []):
        for bucket in group.get("buckets", []):
            fraction = bucket.get("remaining_fraction")
            if not isinstance(fraction, (int, float)) or isinstance(fraction, bool) or not math.isfinite(fraction):
                continue
            if not 0 <= fraction <= 1:
                continue
            try:
                reset = datetime.fromisoformat(bucket.get("reset_time", "").replace("Z", "+00:00")).timestamp()
                if reset <= 0:
                    reset = None
            except (ValueError, TypeError, OSError, OverflowError):
                reset = None
            window = {"5h": 300, "weekly": 10080}.get(bucket.get("window"))
            if window is None:
                continue
            rows.append({
                "provider": "Antigravity", "name": str(group.get("name") or "Models")[:60],
                "limit_id": str(bucket.get("id") or "")[:80],
                "window": window, "used": round((1 - fraction) * 100, 3),
                "remaining": fraction, "reset": reset,
            })
    return rows


def parse_conversations(text):
    tasks = []
    for line in text.splitlines():
        match = CONVERSATION_ROW.match(line)
        if not match or not SESSION_ID.fullmatch(match["id"]):
            continue
        try:
            updated = datetime.strptime(match["modified"], "%Y-%m-%d %H:%M").timestamp()
        except ValueError:
            continue
        state = match["status"].lower()
        status = {
            "idle": "Idle", "completed": "Completed", "failed": "Failed",
            "active": "Unverified active", "running": "Unverified active",
            "busy": "Unverified active",
        }.get(state, "Unknown")
        tasks.append({
            "id": "agy:" + match["id"].lower(), "session_id": match["id"],
            "source": "Antigravity", "provider": "Antigravity", "parent": None,
            "title": match["title"][:250] or "Antigravity conversation",
            "role": "Antigravity", "cwd": "", "status": status,
            "updated": updated, "started": 0, "swarm_events": [],
        })
    return sorted(tasks, key=lambda task: task["updated"], reverse=True)


class Probe:
    """A bounded subprocess polled from the existing shell collector."""
    def __init__(self, args, interval, parse):
        self.args, self.interval, self.parse = args, interval, parse
        self.process = None
        self.output = None
        self.started = 0.0
        self.next_check = 0.0
        self.checked_at = 0.0
        self.available = False
        self.rows = []

    def tick(self, binary):
        now = time.monotonic()
        if self.process is not None:
            if self.process.poll() is None:
                if now - self.started < TIMEOUT:
                    return
                self.available = False
                self.close()
                self.next_check = now + self.interval
                return
            try:
                self.output.seek(0)
                raw = self.output.read(MAX_OUTPUT + 1)
                if self.process.returncode != 0 or len(raw) > MAX_OUTPUT:
                    raise ValueError("Antigravity probe unsuccessful")
                rows = self.parse(raw.decode("utf-8"))
                self.rows = rows
                self.available = True
                self.checked_at = time.time()
            except (ValueError, TypeError, AttributeError, UnicodeError):
                self.available = False
            finally:
                self.close()
                self.next_check = now + self.interval
        if binary and now >= self.next_check:
            try:
                self.output = tempfile.TemporaryFile()
                self.process = subprocess.Popen(
                    [binary, *self.args], stdout=self.output, stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL, env=subscription_env(),
                )
                self.started = now
            except OSError:
                self.available = False
                self.close()
                self.next_check = now + self.interval

    def close(self):
        if self.process is not None and self.process.poll() is None:
            self.process.kill()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
        if self.output is not None:
            self.output.close()
        self.process = None
        self.output = None


class AntigravityMonitor:
    def __init__(self):
        self.quota = Probe(["usage", "--json"], QUOTA_INTERVAL, lambda text: parse_quota(json.loads(text)))
        self.sessions = Probe(["conversations", "list", "--sort", "age", "--limit", "100"],
                              SESSION_INTERVAL, parse_conversations)

    def snapshot(self):
        binary = shutil.which("agy")
        self.quota.tick(binary)
        self.sessions.tick(binary)
        return {
            "installed": bool(binary),
            "quota": self.quota.rows,
            "quotaAvailable": self.quota.available and bool(self.quota.rows),
            "quotaCheckedAt": self.quota.checked_at,
            "sessions": self.sessions.rows,
            "sessionsAvailable": self.sessions.available,
        }

    def close(self):
        self.quota.close()
        self.sessions.close()


monitor = AntigravityMonitor()
atexit.register(monitor.close)
