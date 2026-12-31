"""On-demand, native Qt agent command center."""
import datetime
import re
from pathlib import Path
import subprocess
import sys
from PySide6.QtCore import QObject, QThread, QTimer, Signal, Qt, QStandardPaths
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QTableWidget, QTableWidgetItem, QHeaderView, QProgressBar,
    QFrame, QTabWidget, QTextBrowser,
)
from sources import collect
from cli import launch_terminal
from orchestration import Orchestration

STATUS_COLORS = {"Running": "#83b9ac", "Needs attention": "#ebc47e",
                 "Waiting for approval": "#f7b86d", "Waiting for input": "#91bdf4",
                 "Waiting for approval + input": "#f7b86d",
                 "Completed": "#9ac78e", "Failed": "#f09396",
                 "Interrupted": "#b6a1c8", "Unknown": "#a0a5b1",
                 "Unverified active": "#ebc47e", "Idle": "#a0a5b1"}


WAITING = {"Waiting for approval", "Waiting for input", "Waiting for approval + input", "Needs attention"}


def format_time(value):
    try:
        return datetime.datetime.fromtimestamp(float(value)).strftime("%b %d, %H:%M")
    except (TypeError, ValueError, OSError, OverflowError):
        return "—"


class Worker(QObject):
    ready = Signal(dict)

    def run(self):
        try:
            result = collect()
        except Exception as error:
            result = {"tasks": [], "quota": [], "quota_available": False, "live": False, "collector_failed": True,
                      "errors": [f"Collector error: {type(error).__name__}"]}
        self.ready.emit(result)


class Dashboard(QMainWindow):
    def __init__(self, initial_view="dashboard"):
        super().__init__()
        self.setWindowTitle("Agent Desktop")
        self.resize(1080, 720)
        self.tasks = []
        self.worker_thread = None
        self.root = QWidget()
        self.setCentralWidget(self.root)
        layout = QVBoxLayout(self.root)
        layout.setContentsMargins(22, 20, 22, 18)
        header = QHBoxLayout()
        title = QLabel("Agent Desktop")
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch()
        for label, command in [("New monitored Codex", ["launch"]), ("Sessions", ["sessions"]),
                               ("Diagnose", ["diagnose"])]:
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, c=command: self.command(c))
            header.addWidget(button)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        header.addWidget(refresh)
        layout.addLayout(header)
        self.summary = QLabel("Loading agent activity…")
        self.summary.setObjectName("summary")
        layout.addWidget(self.summary)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        page = QWidget()
        main = QVBoxLayout(page)
        self.quotas = QVBoxLayout()
        main.addLayout(self.quotas)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Task", "Status", "Agent", "Workspace", "Updated"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 5):
            self.table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.cellDoubleClicked.connect(self.open_task)
        main.addWidget(self.table, 1)
        self.tabs.addTab(page, "Overview")
        self.orchestration = Orchestration(self.open_record, STATUS_COLORS, format_time)
        self.tabs.addTab(self.orchestration, "Orchestration")
        self.muse = QTextBrowser()
        self.tabs.addTab(self.muse, "Muse receipts")
        if initial_view == "orchestration":
            self.tabs.setCurrentWidget(self.orchestration)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.timer = QTimer(self)
        self.timer.setInterval(2500)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def show_view(self, view, session=None):
        if view == "orchestration":
            self.tabs.setCurrentWidget(self.orchestration)
            if session:
                self.orchestration.focus_session(session)
            self.showMaximized()
        else:
            self.tabs.setCurrentIndex(0)
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def command(self, arguments):
        subprocess.Popen([str(Path(__file__).resolve().parents[1] / "bin/agent-desktop"), *arguments],
                         start_new_session=True)

    def refresh(self):
        if self.worker_thread is not None:
            return
        self.status.setText("Refreshing…")
        self.worker_thread = QThread(self)
        self.worker = Worker()
        self.worker.moveToThread(self.worker_thread)
        self.worker_thread.started.connect(self.worker.run)
        self.worker.ready.connect(self.render)
        self.worker.ready.connect(self.worker_thread.quit, Qt.ConnectionType.DirectConnection)
        self.worker_thread.finished.connect(self.worker.deleteLater)
        self.worker_thread.finished.connect(self.worker_finished)
        self.worker_thread.start()

    def worker_finished(self):
        self.worker_thread.deleteLater()
        self.worker_thread = None

    def render(self, data):
        if self.tasks and data.get("collector_failed"):
            self.status.setText("Refresh failed; displaying last successful snapshot. " + " · ".join(data["errors"]))
            return
        if self.tasks and data.get("history_unavailable"):
            # A history read failure need not hide authoritative daemon updates.
            live_tasks = {task["id"]: task for task in data["tasks"]}
            for task in self.tasks:
                if task["id"] not in live_tasks:
                    prior = dict(task)
                    if prior.pop("live_owner", None) and prior["status"] in WAITING | {"Running"}:
                        prior["status"] = "Unverified active"
                    live_tasks[prior["id"]] = prior
            data = dict(data, tasks=list(live_tasks.values()))
        previous_tasks = self.tasks
        self.tasks = sorted(data["tasks"], key=lambda task: (
            task["status"] not in WAITING | {"Running", "Unverified active"},
            -(task.get("updated") or 0)))
        approval = sum("Waiting for approval" in task["status"] for task in self.tasks)
        user_input = sum(task["status"] in ("Waiting for input", "Waiting for approval + input") for task in self.tasks)
        self.summary.setText("  ·  ".join([
            f"{approval} waiting for approval", f"{user_input} waiting for input",
            f"{sum(task['status'] == 'Running' for task in self.tasks)} running",
            f"{sum(task['status'] == 'Unverified active' for task in self.tasks)} recorded active",
            f"{sum(task['status'] == 'Completed' for task in self.tasks)} completed",
        ]))
        while self.quotas.count():
            item = self.quotas.takeAt(0)
            item.widget().deleteLater()
        if not data.get("quota_available", False) and data["quota"]:
            self.quotas.addWidget(QLabel("Quota snapshot is cached; live refresh unavailable."))
        if not data["quota"]:
            self.quotas.addWidget(QLabel("Codex subscription quota unavailable; use the Codex usage panel."))
        for quota in data["quota"]:
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            label = QLabel(f"{quota['name']} · {quota['window'] or '?'} min")
            bar = QProgressBar()
            bar.setValue(max(0, min(100, round(quota["used"]))))
            bar.setFormat("%p% used")
            line.addWidget(label)
            line.addWidget(bar, 1)
            line.addWidget(QLabel(f"Resets {format_time(quota['reset'])}"))
            self.quotas.addWidget(row)
        if self.tasks != previous_tasks:
            self.render_tasks()
        receipts = data.get("muse_events", [])
        self.muse.setPlainText("\n\n".join(
            f"{event['ts']}\n{event['summary']}" + (f"\nNeeds your attention: {event['needs_zack']}" if event['needs_zack'] else "")
            for event in receipts) or "No explicit Muse completion receipts found.")
        self.status.setText(" · ".join(data["errors"]) or "Connected to Codex")

    def render_tasks(self):
        self.table.setRowCount(len(self.tasks))
        for row, task in enumerate(self.tasks):
            values = [task["title"], task["status"], task["source"],
                      Path(task["cwd"]).name or "—", format_time(task["updated"])]
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setToolTip(str(value))
                if column == 1:
                    item.setForeground(QColor(STATUS_COLORS.get(value, "#bfc4cf")))
                self.table.setItem(row, column, item)
        self.orchestration.set_tasks(self.tasks)

    def open_task(self, row, _column):
        self.open_record(self.tasks[row])

    def open_record(self, task):
        session = task["id"] if task["source"] == "Codex" else task.get("session_id")
        if session and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", session):
            if task.get("live_owner"):
                launch_terminal("codex", "resume", "--remote", "unix://", session)
            else:
                subprocess.Popen(["xdg-open", f"codex://threads/{session}"],
                                 start_new_session=True)

    def closeEvent(self, event):
        self.timer.stop()
        if self.worker_thread:
            self.worker_thread.quit()
            self.worker_thread.wait(17000)
        event.accept()


STYLE = """
QWidget { background: #151922; color: #e0e5ef; font-size: 13px; }
QLabel#title { font-size: 25px; font-weight: bold; }
QLabel#summary { color: #aeb9cb; font-size: 15px; padding: 6px 0; }
QPushButton { background: #262e3d; border: 1px solid #3a475b; border-radius: 6px; padding: 8px 13px; }
QPushButton:hover { background: #35435a; }
QTabBar::tab { background: #202838; padding: 10px 17px; }
QTabBar::tab:selected { background: #34465a; }
QTableWidget { background: #1a202b; border: 1px solid #303a4b; gridline-color: #283140; }
QHeaderView::section { background: #222b3b; border: 0; padding: 8px; color: #adc1da; }
QTableWidget::item { padding: 5px; }
QTableWidget::item:selected { background: #31445a; }
QProgressBar { border: 0; background: #303a4b; color: white; border-radius: 4px; text-align: center; }
QProgressBar::chunk { background: #446b80; border-radius: 4px; }
"""


def main(view="dashboard", session=None):
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Agent Desktop")
    app.setDesktopFileName("agent-desktop")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    runtime = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.RuntimeLocation)
    socket_name = str(Path(runtime) / "agent-desktop.sock")
    client = QLocalSocket()
    client.connectToServer(socket_name)
    if client.waitForConnected(250):
        client.write((view + (":" + session if session else "")).encode())
        client.flush()
        client.waitForBytesWritten(250)
        client.disconnectFromServer()
        return 0
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(socket_name):
        QLocalServer.removeServer(socket_name)
        if not server.listen(socket_name):
            print("Unable to acquire the Agent Desktop window socket", file=sys.stderr)
            return 1
    window = Dashboard(view)

    def handle_connection():
        while server.hasPendingConnections():
            peer = server.nextPendingConnection()

            def read_view(socket=peer):
                request = bytes(socket.readAll()).decode(errors="replace").strip()
                requested_view, _, requested_session = request.partition(":")
                if requested_view in ("dashboard", "orchestration"):
                    selected = requested_session if re.fullmatch(r"(?:[A-Za-z0-9_-]{1,100}|bridge:[0-9a-f]{16})", requested_session) else None
                    window.show_view(requested_view, selected)
                socket.disconnectFromServer()

            peer.readyRead.connect(read_view)
            peer.disconnected.connect(peer.deleteLater)
            if peer.bytesAvailable():
                read_view()

    server.newConnection.connect(handle_connection)
    window.show_view(view, session)
    result = app.exec()
    server.close()
    return result


if __name__ == "__main__":
    sys.exit(main())
