"""Regression coverage for the shell-to-dashboard status handoff."""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
from snapshot_cache import MAX_AGE, read_snapshot, write_snapshot


class SnapshotCacheTest(unittest.TestCase):
    def test_atomic_private_cache_and_expiry(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "status.json"
            data = {"tasks": [{"id": "agent", "status": "Running"}], "quota": [], "errors": []}
            write_snapshot(data, path)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(read_snapshot(path), data)
            data["tasks"][0]["status"] = "Completed"
            write_snapshot(data, path)
            self.assertEqual(read_snapshot(path), data)
            expired = time.time() - MAX_AGE - 1
            os.utime(path, (expired, expired))
            self.assertIsNone(read_snapshot(path))

    def test_invalid_public_or_symlink_cache_is_not_used(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "status.json"
            data = {"tasks": [], "quota": [], "errors": []}
            write_snapshot(data, path)
            path.chmod(0o644)
            self.assertIsNone(read_snapshot(path))
            path.chmod(0o600)
            link = path.with_name("link")
            link.symlink_to(path)
            self.assertIsNone(read_snapshot(link))
            path.write_text("{bad")
            self.assertIsNone(read_snapshot(path))


if __name__ == "__main__":
    unittest.main()
