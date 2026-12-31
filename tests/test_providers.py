"""Subscription routing and Antigravity CLI response coverage."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
from antigravity import parse_conversations, parse_quota
from providers import antigravity_command, choose_provider
from shell_status import status_snapshot


class ProviderTest(unittest.TestCase):
    def test_subscription_quota(self):
        rows = parse_quota({"status": "SUCCESS", "command": {"name": "usage", "data": {"groups": [
            {"name": "Gemini Models", "buckets": [
                {"id": "gemini-weekly", "window": "weekly", "remaining_fraction": .75,
                 "reset_time": "2027-01-06T00:00:00Z"},
                {"id": "gemini-5h", "window": "5h", "remaining_fraction": .95},
            ]},
        ]}}})
        self.assertEqual([(row["provider"], row["window"], row["used"]) for row in rows],
                         [("Antigravity", 10080, 25), ("Antigravity", 300, 5)])
        self.assertEqual(parse_quota({"status": "ERROR"}), [])
        self.assertEqual(status_snapshot({"tasks": [], "antigravity": {"quota": rows}})["quota"], rows)

    def test_new_task_routing(self):
        now = 1000
        codex = {"limit_id": "codex", "used": 99, "reset": 1500}
        agy = {"name": "Gemini Models", "remaining": .5, "reset": 1500}
        snapshot = {"quota_available": True, "quota_checked_at": now, "quota": [codex],
                    "antigravity": {"installed": True, "quotaAvailable": True,
                                    "quotaCheckedAt": now, "quota": [agy]}}
        self.assertEqual(choose_provider("auto", snapshot, now), "codex")
        self.assertEqual(choose_provider("antigravity", snapshot, now), "antigravity")
        codex["used"] = 100
        self.assertEqual(choose_provider("auto", snapshot, now), "antigravity")
        self.assertEqual(choose_provider("codex", snapshot, now), "codex")
        self.assertEqual(choose_provider("auto", snapshot, now + 181), "codex")
        agy["remaining"] = 0
        self.assertEqual(choose_provider("auto", snapshot, now), "codex")
        agy["remaining"] = .5
        codex["reset"] = now - 1
        self.assertEqual(choose_provider("auto", snapshot, now), "codex")
        self.assertEqual(choose_provider("auto", {}, now), "codex")

    def test_saved_conversation(self):
        identifier = "fb12ab34-1122-3344-5566-1234567890ab"
        tasks = parse_conversations(f"{identifier}  10.2 KB  2026-12-31 12:12  idle  Example task\n")
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["id"], "agy:" + identifier)
        self.assertEqual(tasks[0]["status"], "Idle")
        self.assertEqual(tasks[0]["source"], "Antigravity")
        self.assertEqual(antigravity_command(sessions=True)[-1], "agentview")
        self.assertIn("--sandbox", antigravity_command(diagnostic="Inspect"))
        self.assertIn('"useG1Credits":false', antigravity_command()[2])
