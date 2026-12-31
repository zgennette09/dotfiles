# Agentic Desktop

Version-controlled configuration and AI integrations for a CachyOS desktop running Hyprland, Caelestia, Foot, and Fish.

## Baseline

`config/` contains a snapshot of the selected desktop configuration files. Paths are relative to `~/.config/`. The baseline was captured before implementing the AI integrations. The original desktop configuration has not been modified.

The repository tracks desktop configuration and future integration source code. Authentication, agent histories, runtime state, and locally stored credentials belong outside the repository.

## Planned integrations

- Shared system instructions and agent skills
- Global agent access
- AI-assisted system diagnostics
- Caelestia agent dashboard
- Visual orchestration workspace
- Muse and agent bridge integration

Voice dictation is deferred.

## Development and installation

The integration is provided by the repository's `bin/agent-desktop` launcher. Run
`python3 desktop/install.py` from the repository to install managed links and the
Hyprland user binding block. The installer preserves pre-existing agent instruction
files and unmanaged custom bindings. Reload Hyprland after installation.

- Super + grave: persistent Codex terminal in the dedicated agent workspace.
- Super + Ctrl + A: open the built-in Codex session browser.

### Diagnostics

- Super + Ctrl + X: open a read-only Codex diagnostic task.
- `agent-desktop diagnose --pid 1234`: investigate a recent crash.
- To activate the crash watcher, run `systemctl --user daemon-reload` and
  `systemctl --user enable --now agent-desktop-crashes.service`.
  It subscribes to journal crash records for the current UID and offers an
  actionable notification. It consumes no model quota until clicked. Journal and
  graphical-session permissions must be available; inspect the unit journal if it
  cannot start. Only the PID is passed to the agent.

### Dashboard

`agent-desktop dashboard` opens the native Qt dashboard (Python 3 with PySide6,
already installed on the target PC). The Caelestia launcher exposes Agent Desktop,
and Super + Ctrl + A opens it. Refreshes occur only while the window is open.
Codex session metadata is read from its local SQLite database using read-only
connections; the existing app-server proxy supplies live state and subscription
limits when available. Recorded in-progress state is labeled unverified when the
live connection is unavailable. No credential files are accessed.

### Orchestration workspace

Super + Ctrl + O opens the maximized orchestration view; the dashboard also has
an Orchestration tab. Select a root session to inspect observed agent-child edges,
pan the graph, click nodes for metadata, and open the corresponding Codex session.
The activity list shows recorded creation and latest activity timestamps. It
reflects actual relationships from Codex's local thread state; if no child is
recorded, the session is rendered alone. The overview provides the task/status list.

### Muse integration

The dashboard reads the existing agent-bridge ledger, verifies running tasks
through its authenticated loopback endpoint where available, and associates
Codex delegations with the actual Codex thread identifier recorded by the bridge.
The Muse receipts tab displays existing explicit completion notifications from
the notify-muse event ledger. It never sends routine notifications. Muse or
another local agent can run `agent-desktop bridge-status` for structured status
metadata. The existing bridge, authentication and allowlist remain in place.

Select a node to see its recent recorded tool activity and changed file paths
when Codex history contains file-change records. Graph pan, zoom and selection
are preserved during refreshes of the same session.

### Rollback

Close Agent Desktop and its optional Codex terminal, then run
`python3 desktop/install.py --uninstall` and `hyprctl reload`. This stops the
managed crash watcher and removes this integration's links and binding block.
It preserves unrelated user configuration and existing agent instructions.
The initial Git commit also records the desktop configuration baseline.
