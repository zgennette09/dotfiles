"""Native shell feed and generated patch regression checks."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
from shell_status import status_snapshot
from caelestia_overlay import generate, check_owned


class ShellIntegrationTest(unittest.TestCase):
    def test_live_groups_rank_above_recorded_activity(self):
        base = {"source": "Codex", "updated": 10}
        tasks = [
            dict(base, id="lead", parent=None, title="Lead", status="Running", live_owner="daemon"),
            dict(base, id="child", parent="lead", title="Review", status="Waiting for input", live_owner="daemon"),
            dict(base, id="private", parent=None, title="Private", status="Unverified active", updated=99),
        ]
        snapshot = status_snapshot({"tasks": tasks, "live": True})
        self.assertEqual((snapshot["running"], snapshot["waiting"], snapshot["recorded"]), (1, 1, 1))
        self.assertEqual(snapshot["groups"][0]["root"]["id"], "lead")
        self.assertEqual(snapshot["groups"][0]["children"][0]["id"], "child")
        self.assertEqual(snapshot["groups"][1]["root"]["status"], "Recorded active")

    def test_overlay_refuses_local_edits(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "upstream"
            bar = source / "modules/bar/Bar.qml"
            dashboard = source / "modules/dashboard/Content.qml"
            for directory in (bar.parent / "components", dashboard.parent, source / "services"):
                directory.mkdir(parents=True)
            from caelestia_overlay import BAR_MODEL, BAR_DELEGATE, TAB_ENTRY, TAB_COMPONENT
            bar.write_text(BAR_MODEL + "\n" + BAR_DELEGATE)
            dashboard.write_text(TAB_ENTRY + "\n" + TAB_COMPONENT)
            destination = Path(temporary) / "generated"
            generate(source, destination)
            self.assertIn("agentDesktop", (destination / "modules/bar/Bar.qml").read_text())
            self.assertIn("agentsComponent", (destination / "modules/dashboard/Content.qml").read_text())
            check_owned(destination)
            (destination / "modules/dashboard/AgentsTab.qml").write_text("local edit")
            with self.assertRaises(RuntimeError):
                check_owned(destination)


if __name__ == "__main__":
    unittest.main()
