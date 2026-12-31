"""Visualize observed parent-child agent relationships and recorded activity."""
from collections import defaultdict
from PySide6.QtCore import Qt, QProcess, QTimer, QSignalBlocker
from PySide6.QtGui import QColor, QBrush, QPen, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QPushButton,
    QGraphicsView, QGraphicsScene, QGraphicsRectItem, QGraphicsSimpleTextItem,
    QSplitter, QListWidget, QListWidgetItem, QTextBrowser,
)
from pathlib import Path
import json
import sys

NODE_WIDTH, NODE_HEIGHT = 245, 104
X_GAP, Y_GAP = 42, 28


def graph_roots(tasks):
    by_id = {task["id"]: task for task in tasks}
    children = defaultdict(list)
    roots = []
    for task in tasks:
        parent = task.get("parent")
        if parent and parent in by_id and parent != task["id"]:
            children[parent].append(task["id"])
        else:
            roots.append(task["id"])
    # Retain even malformed cyclic data as inspectable standalone roots.
    visited = set()

    def visit(node):
        if node in visited:
            return
        visited.add(node)
        for child in children[node]:
            visit(child)

    for root in roots:
        visit(root)
    for task in tasks:
        if task["id"] not in visited:
            roots.append(task["id"])
            visit(task["id"])
    return by_id, children, roots


def layout_tree(root, children):
    positions = {}
    links = []
    next_leaf = 0

    def visit(node, depth):
        nonlocal next_leaf
        if node in positions:
            return None
        positions[node] = (depth, 0)
        child_rows = []
        for child in children.get(node, []):
            row = visit(child, depth + 1)
            if row is not None:
                child_rows.append(row)
                links.append((node, child))
        if child_rows:
            row = (child_rows[0] + child_rows[-1]) / 2
        else:
            row = next_leaf
            next_leaf += 1
        positions[node] = (depth, row)
        return row

    visit(root, 0)
    return positions, links


def compact(text, max_chars):
    return text if len(text) <= max_chars else text[:max_chars - 1] + "…"


class Node(QGraphicsRectItem):
    def __init__(self, task, x, y, colors):
        super().__init__(0, 0, NODE_WIDTH, NODE_HEIGHT)
        self.task_id = task["id"]
        self.setPos(x, y)
        self.setBrush(QBrush(QColor("#222d3e")))
        self.setPen(QPen(QColor(colors.get(task["status"], "#929caf")), 2))
        self.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIsSelectable)
        for text, offset, color in [
            (compact(task["status"].upper(), 30), 10, colors.get(task["status"], "#929caf")),
            (compact(task["title"], 28), 32, "#edf1f8"),
            (compact(task["role"], 31), 58, "#aeb9cb"),
            (compact(Path(task["cwd"]).name or "Workspace unavailable", 29), 79, "#aeb9cb"),
        ]:
            label = QGraphicsSimpleTextItem(text, self)
            label.setBrush(QBrush(QColor(color)))
            label.setPos(12, offset)
            label.setAcceptedMouseButtons(Qt.MouseButton.NoButton)


class Orchestration(QWidget):
    def __init__(self, opener, colors, format_time):
        super().__init__()
        self.opener = opener
        self.colors = colors
        self.format_time = format_time
        self.by_id = {}
        self.children = {}
        self.roots = []
        self.selected = None
        self.displayed_root = None
        self.requested_root = None
        self.activity_process = QProcess(self)
        self.activity_process.setProgram(sys.executable)
        self.activity_process.finished.connect(self.activity_finished)
        self.activity_process.errorOccurred.connect(self.activity_error)
        self.activity_process.readyReadStandardError.connect(self.activity_process.readAllStandardError)
        self.activity_timer = QTimer(self)
        self.activity_timer.setSingleShot(True)
        self.activity_timer.setInterval(4500)
        self.activity_timer.timeout.connect(self.activity_process.kill)
        self.activity_wanted = None
        self.activity_loading = None
        self.activity_key = None
        self.activity_lines = []
        self.detail_base = []
        self.activity_stopping = False
        root = QVBoxLayout(self)
        tools = QHBoxLayout()
        tools.addWidget(QLabel("Session"))
        self.picker = QComboBox()
        self.picker.currentIndexChanged.connect(self.redraw)
        tools.addWidget(self.picker, 1)
        zoom_out = QPushButton("−")
        zoom_out.clicked.connect(lambda: self.view.scale(0.8, 0.8))
        tools.addWidget(zoom_out)
        zoom_in = QPushButton("+")
        zoom_in.clicked.connect(lambda: self.view.scale(1.25, 1.25))
        tools.addWidget(zoom_in)
        fit = QPushButton("Fit graph")
        fit.clicked.connect(self.fit)
        tools.addWidget(fit)
        root.addLayout(tools)
        self.notice = QLabel("Select a session to inspect its recorded agent relationships.")
        self.notice.setWordWrap(True)
        root.addWidget(self.notice)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.scene = QGraphicsScene()
        self.scene.selectionChanged.connect(self.select_node)
        self.view = QGraphicsView(self.scene)
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.view.setBackgroundBrush(QBrush(QColor("#141a24")))
        splitter.addWidget(self.view)
        side = QWidget()
        panel = QVBoxLayout(side)
        panel.addWidget(QLabel("Selected agent"))
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(False)
        panel.addWidget(self.detail, 1)
        self.open = QPushButton("Open session")
        self.open.setEnabled(False)
        self.open.clicked.connect(lambda: self.opener(self.by_id[self.selected]) if self.selected in self.by_id else None)
        panel.addWidget(self.open)
        panel.addWidget(QLabel("Recorded activity"))
        self.timeline = QListWidget()
        self.timeline.itemClicked.connect(self.select_timeline)
        panel.addWidget(self.timeline, 1)
        splitter.addWidget(side)
        splitter.setSizes([720, 300])
        root.addWidget(splitter, 1)

    def focus_session(self, session):
        self.requested_root = session
        if session in self.roots:
            self.picker.setCurrentIndex(self.picker.findData(session))
            self.requested_root = None

    def set_tasks(self, tasks):
        previous = self.requested_root or self.picker.currentData()
        self.by_id, self.children, self.roots = graph_roots(tasks)
        self.roots.sort(key=lambda node: (not bool(self.children.get(node)),
                                         -(self.by_id[node].get("updated") or 0)))
        self.picker.blockSignals(True)
        self.picker.clear()
        for node in self.roots:
            marker = " · swarm" if self.children.get(node) else ""
            self.picker.addItem(compact(self.by_id[node]["title"], 80) + marker, node)
        index = self.picker.findData(previous)
        self.picker.setCurrentIndex(max(0, index))
        if self.requested_root == previous and index >= 0:
            self.requested_root = None
        self.picker.blockSignals(False)
        self.redraw()

    def redraw(self):
        root = self.picker.currentData()
        same_root = root == self.displayed_root
        previous = self.selected if same_root else root
        previous_transform = self.view.transform()
        previous_center = self.view.mapToScene(self.view.viewport().rect().center())
        self.displayed_root = root
        blocker = QSignalBlocker(self.scene)
        self.scene.clear()
        self.timeline.clear()
        self.selected = None
        self.detail.clear()
        self.open.setEnabled(False)
        if root not in self.by_id:
            self.notice.setText("No session metadata available.")
            blocker.unblock()
            self.select_node()
            return
        positions, links = layout_tree(root, self.children)
        self.notice.setText(
            f"{len(positions)} observed agent{'s' if len(positions) != 1 else ''} · {len(links)} recorded relationship{'s' if len(links) != 1 else ''}"
            if links else "Single recorded session. No child-agent relationship is available for this session."
        )
        coords = {node: (depth * (NODE_WIDTH + X_GAP), row * (NODE_HEIGHT + Y_GAP))
                  for node, (depth, row) in positions.items()}
        for parent, child in links:
            px, py = coords[parent]
            cx, cy = coords[child]
            start_x, start_y = px + NODE_WIDTH, py + NODE_HEIGHT / 2
            end_x, end_y = cx, cy + NODE_HEIGHT / 2
            mid = (start_x + end_x) / 2
            path = QPainterPath()
            path.moveTo(start_x, start_y)
            path.cubicTo(mid, start_y, mid, end_y, end_x, end_y)
            self.scene.addPath(path, QPen(QColor("#6a809e"), 2))
        for node, (x, y) in coords.items():
            graphic = Node(self.by_id[node], x, y, self.colors)
            self.scene.addItem(graphic)
            if node == (previous if previous in positions else root):
                graphic.setSelected(True)
        self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-24, -24, 24, 24))
        events = []
        for node in positions:
            task = self.by_id[node]
            for event in task.get("swarm_events", []):
                child = event["child"]
                if child in positions and event.get("timestamp"):
                    events.append((event["timestamp"], "Subagent " + event["kind"], child))
            if task.get("started"):
                events.append((task["started"], "Session created", node))
            if task.get("updated"):
                events.append((task["updated"], task["status"], node))
        for timestamp, description, node in sorted(events, reverse=True):
            item = QListWidgetItem(f"{self.format_time(timestamp)} · {description}\n{compact(self.by_id[node]['title'], 48)}")
            item.setData(Qt.ItemDataRole.UserRole, node)
            self.timeline.addItem(item)
        if same_root:
            self.view.setTransform(previous_transform)
            self.view.centerOn(previous_center)
        else:
            self.fit()
        blocker.unblock()
        self.select_node()

    def fit(self):
        if self.scene.items():
            self.view.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)
            if self.view.transform().m11() > 1.1:
                self.view.resetTransform()
                self.view.centerOn(self.scene.sceneRect().center())

    def select_timeline(self, item):
        node = item.data(Qt.ItemDataRole.UserRole)
        for graphic in self.scene.items():
            if isinstance(graphic, Node):
                graphic.setSelected(graphic.task_id == node)
                if graphic.task_id == node:
                    self.view.centerOn(graphic)

    def select_node(self):
        selected = self.scene.selectedItems()
        if not selected:
            self.selected = None
            self.activity_wanted = None
            self.detail_base = []
            self.detail.clear()
            self.open.setEnabled(False)
            return
        node = selected[0]
        if not isinstance(node, Node) or node.task_id not in self.by_id:
            return
        self.selected = node.task_id
        task = self.by_id[self.selected]
        parent = self.by_id.get(task.get("parent"), {})
        text = [
            task["title"], "",
            f"Status: {task['status']}", f"Source: {task['source']}",
            f"Status source: {task.get('live_owner', 'Recorded history')}",
            f"Role: {task['role']}", f"Workspace: {task['cwd'] or 'Unknown'}",
            f"Parent: {parent.get('title', 'None recorded')}",
            f"Children: {len(self.children.get(self.selected, []))}",
            f"Last recorded activity: {self.format_time(task['updated'])}", "",
            f"Session ID: {task['id']}",
        ]
        if task.get("agent_path"):
            text += [f"Agent path: {task['agent_path']}"]
        session = task["id"] if task["source"] == "Codex" else task.get("session_id")
        self.detail_base = text
        self.activity_wanted = (session, task.get("updated")) if session and task.get("provider") != "Antigravity" else None
        self.render_activity()
        self.start_activity()
        self.open.setEnabled(task["source"] == "Codex" or bool(task.get("session_id")))

    def render_activity(self):
        text = list(self.detail_base)
        if self.activity_wanted is not None:
            if self.activity_wanted == self.activity_key:
                text += self.activity_lines
            else:
                text += ["", "Loading recorded activity…"]
        self.detail.setPlainText("\n".join(text))

    def start_activity(self):
        if (self.activity_stopping or self.activity_wanted is None
                or self.activity_wanted == self.activity_key
                or self.activity_process.state() != QProcess.ProcessState.NotRunning):
            return
        self.activity_loading = self.activity_wanted
        self.activity_process.setArguments([
            str(Path(__file__).with_name("cli.py")), "activity", "--session",
            self.activity_loading[0],
        ])
        self.activity_process.start()
        self.activity_timer.start()

    def activity_finished(self, exit_code, _status):
        self.activity_timer.stop()
        key = self.activity_loading
        self.activity_loading = None
        stdout = bytes(self.activity_process.readAllStandardOutput())
        if self.activity_stopping or key is None:
            return
        lines = []
        try:
            if exit_code != 0 or len(stdout) > 256 * 1024:
                raise ValueError("Activity lookup failed")
            result = json.loads(stdout)
            if result["changed"]:
                lines += ["", "Recorded file changes", *result["changed"]]
            if result["activity"]:
                lines += ["", "Recent recorded activity"] + [
                    f"{self.format_time(ts)} · {kind}" for ts, kind in result["activity"][:12]]
        except (ValueError, TypeError, KeyError, AttributeError):
            lines = ["", "Recorded activity unavailable"]
        self.activity_key, self.activity_lines = key, lines
        if self.activity_wanted == key:
            self.render_activity()
        self.start_activity()

    def activity_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.activity_timer.stop()
            self.activity_key = self.activity_loading
            self.activity_loading = None
            self.activity_lines = ["", "Recorded activity unavailable"]
            if self.activity_wanted == self.activity_key:
                self.render_activity()

    def stop_activity(self):
        self.activity_stopping = True
        self.activity_timer.stop()
        if self.activity_process.state() != QProcess.ProcessState.NotRunning:
            self.activity_process.kill()
