"""Asynchronous Qt status collection; no Python worker threads or GUI waits."""
import json
from pathlib import Path
import sys
import time

from PySide6.QtCore import QObject, QProcess, QTimer, Signal
from snapshot_cache import MAX_BYTES, MAX_AGE, read_snapshot


class SnapshotMonitor(QObject):
    ready = Signal(dict)
    unavailable = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.setProgram(sys.executable)
        self.process.setArguments([str(Path(__file__).with_name("cli.py")), "dashboard-status"])
        self.process.readyReadStandardOutput.connect(self.read_output)
        self.process.readyReadStandardError.connect(self.process.readAllStandardError)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.failed)
        self.buffer = bytearray()
        self.last_data = None
        self.last_error = None
        self.last_update = 0.0
        self.started_at = 0.0
        self.next_retry = 0.0
        self.using_cache = False
        self.stopping = False
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.refresh)

    def start(self):
        self.timer.start()
        self.refresh()

    def refresh(self):
        if self.stopping:
            return
        now = time.monotonic()
        data = read_snapshot()
        if data is not None:
            self.using_cache = True
            if self.process.state() != QProcess.ProcessState.NotRunning:
                self.process.kill()
            self.publish(data)
            return

        self.using_cache = False
        if self.process.state() == QProcess.ProcessState.NotRunning:
            if now >= self.next_retry:
                self.buffer.clear()
                self.started_at = now
                self.process.start()
        elif now - max(self.started_at, self.last_update) > MAX_AGE:
            self.process.kill()
            self.mark_unavailable("Status collector stopped responding; reconnecting…")
        if not self.last_update or now - self.last_update > MAX_AGE:
            self.mark_unavailable("Waiting for agent status; last snapshot retained")

    def publish(self, data):
        self.last_update = time.monotonic()
        # The sample timestamp changes even when all visible data is identical.
        comparable = {key: value for key, value in data.items() if key != "updated"}
        if comparable != self.last_data or self.last_error is not None:
            self.last_data = comparable
            self.last_error = None
            self.ready.emit(data)

    def mark_unavailable(self, message):
        if message != self.last_error:
            self.last_error = message
            self.unavailable.emit(message)

    def read_output(self):
        chunk = bytes(self.process.readAllStandardOutput())
        if self.stopping or self.using_cache:
            return
        self.buffer.extend(chunk)
        if len(self.buffer) > MAX_BYTES:
            self.process.kill()
            self.buffer.clear()
            self.mark_unavailable("Status collector produced an oversized snapshot")
            return
        while b"\n" in self.buffer:
            line, _, self.buffer = self.buffer.partition(b"\n")
            try:
                data = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            if isinstance(data, dict) and isinstance(data.get("tasks"), list):
                self.publish(data)
            elif isinstance(data, dict) and data.get("error"):
                self.mark_unavailable("Agent status temporarily unavailable")

    def failed(self, _error):
        if not self.stopping and not self.using_cache:
            self.next_retry = time.monotonic() + 3
            self.mark_unavailable("Status collector unavailable; retrying…")

    def finished(self, *_args):
        self.buffer.clear()
        if not self.stopping and not self.using_cache:
            self.next_retry = time.monotonic() + 3
            self.mark_unavailable("Status collector disconnected; retrying…")

    def stop(self):
        self.stopping = True
        self.timer.stop()
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
