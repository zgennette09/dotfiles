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

- Super + grave: persistent agent terminal in the dedicated agent workspace.
- Super + Ctrl + A: open Agent Desktop.

### Diagnostics

- Super + Ctrl + X: open an investigative diagnostic using automatic provider selection.
- `agent-desktop diagnose --pid 1234`: investigate a recent crash.
- To activate the crash watcher, run `systemctl --user daemon-reload` and
  `systemctl --user enable --now agent-desktop-crashes.service`.
  It subscribes to journal crash records for the current UID and offers an
  actionable notification. It consumes no model quota until clicked. Journal and
  graphical-session permissions must be available; inspect the unit journal if it
  cannot start. Only the PID is passed to the agent.

### Agent provider selection

Choose **Auto**, **Codex**, or **Antigravity** in the Qt dashboard or the native
Caelestia Agents tab. The selection applies to New, Sessions and Diagnose.
Auto prefers Codex and creates new Antigravity sessions when fresh Codex quota
indicates exhaustion and Antigravity has a fresh available subscription bucket.
Explicit provider choices override Auto. Running sessions keep their provider.

- `agent-desktop launch --agent antigravity`: open the Antigravity CLI in Foot.
- `agent-desktop diagnose --agent antigravity`: start a sandboxed plan-mode diagnostic.
- `agent-desktop sessions --agent codex`: open the shared Codex session browser.
- `agent-desktop antigravity-app`: open the native Antigravity application.

Antigravity CLI launches use the signed-in account and session-scoped settings
that disable Google One credit overage. The collector uses `agy usage --json`
about every two minutes and `agy conversations list` about every 30 seconds.
The overview and orchestration graph show saved Antigravity conversations;
verified live subagent and approval tracking currently comes from the Codex
shared daemon and existing bridge. Antigravity's native Agent View provides its
own conversation and attention list. Shared skills are linked into
`~/.gemini/config/skills` by the installer.

### Dashboard

`agent-desktop dashboard` opens the native Qt dashboard (Python 3 with PySide6,
already installed on the target PC). The Caelestia launcher exposes Agent Desktop,
and Super + Ctrl + A opens it. The window consumes a private atomic snapshot
from the existing Caelestia-owned status process. If the shell feed is absent,
an asynchronous child process collects the same data. Codex session metadata
is read from its local SQLite database using read-only connections. The
documented local app-server WebSocket supplies live state and
subscription limits for sessions it owns. Recorded in-progress state is labeled
unverified for other owners. No Codex credential files are accessed.

### Orchestration workspace

Super + Ctrl + O opens the maximized orchestration view; the dashboard also has
an Orchestration tab. Select a root session to inspect observed agent-child edges,
pan the graph, click nodes for metadata, and open the corresponding agent session.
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

### Live monitoring and approvals

The dashboard polls the managed Codex app-server's documented Unix WebSocket
control endpoint approximately every 2.5 seconds while the window is open. It
reads only loaded threads, distinguishes running, waiting for approval, waiting
for input and idle states, and adds actual parent relationships from live
metadata when history has not caught up. It does not attach to, resume or answer
any session as part of observation.

Select **Codex** and **New agent** in the dashboard, use
`agent-desktop launch --agent codex`, or use the default automatic selection
to start a terminal session on the shared local Codex daemon
(`codex --remote unix://`). The existing Codex daemon starts only when needed.
Its sessions and their subagents can report verified runtime state. Open a live
session from its node to reach the Codex terminal and respond to requests.

Codex Desktop may run its own private app-server. A separate daemon reports
such threads as not loaded; the dashboard preserves recorded activity and can
open the original conversation via its Codex deep link. Exact pending approval
or input status requires the server that actually owns the turn.

Transport and status mapping regression tests: `python3 -B -m unittest discover -s tests`.

### Codex Desktop on the shared daemon

Desktop build 26.1218.102019 contains a local-daemon launch switch, but it falls
back to its private stdio server when Desktop supplies its configuration
overrides (including native app tools). The supported Desktop SSH connection
offers a way to use the same PC as a remote execution host without switching
to the terminal. It does not migrate existing Desktop-local chats.

On this host, the existing SSH service is already enabled. From the repository:

- `python3 desktop/desktop_connection.py install` creates a dedicated loopback
  SSH identity and pins the existing local server host key. The authorization
  accepts connections from 127.0.0.1 only. No server settings are changed.
- `python3 desktop/desktop_connection.py open` opens the Desktop connection
  setup for the `agent-desktop-local` alias. Connect and select a project folder
  on the same machine (for example this repository) in the Desktop interface.
- `python3 desktop/desktop_connection.py verify` checks the SSH connection
  against the running shared Codex daemon.
- `python3 desktop/desktop_connection.py uninstall` removes the dedicated
  SSH authorization, key, pinned host file and managed SSH configuration.
  Remove the host entry from Desktop settings if you added it.

The SSH key is generated locally under `~/.ssh`, never stored in Git. Existing
local Desktop conversations remain on their original private server. Desktop
remote projects may have different local-app tool availability.

### Native Caelestia Agents tab and bar

Caelestia 2.7 does not yet expose a usable public dashboard/bar plugin API.
The integration generates a user-level Quickshell override from the installed
Caelestia package, adding only the Agents tab and its bar indicator. The system
package and your Caelestia theme configuration remain untouched. Source QML
and the overlay builder are versioned; the generated overlay is not.

- Click the agent-tree icon on the vertical bar, or open the dashboard's
  **Agents** tab.
- The colored count shows verified running agents, an exclamation count
  indicates agents needing approval/input, and a tilde count indicates
  recorded activity without authoritative live status.
- Sessions expand into their observed child agents. Click a row to open its
  full orchestration graph. The tab includes subscription usage and an overview
  shortcut.
- `caelestia shell ipc agents open` opens the tab on the active monitor;
  `caelestia shell ipc agents status` returns the compact indicator status.

A single shell-owned Python process refreshes agent metadata about every four
seconds, with quota caching and no model calls or background app-server startup.
The QML uses Caelestia's existing palette, type, spacing and radius tokens.

The standard installer also generates the overlay. After a Caelestia package
update, regenerate it with `python3 desktop/caelestia_overlay.py install`
from the repository (the generator refuses incompatible upstream changes or
unmanaged local edits), then restart Caelestia. To restore stock Caelestia, stop
the shell, run `python3 desktop/caelestia_overlay.py uninstall`, then start it.


### Dashboard responsiveness

The desktop dashboard reads the same user-private runtime snapshot as the
Caelestia feed (approximately four-second updates). It no longer creates Qt
worker threads for each refresh. Details for a selected agent are read by a
bounded asynchronous child process, so database or daemon delays cannot block
the UI event loop. When the shell feed is unavailable, an asynchronous fallback
collector reconnects and retains the last valid view.

The shared file lives in the user's runtime directory with mode 0600 and is
replaced atomically. It is not part of the dotfiles repository. The dashboard
also acknowledges local window requests, so an unresponsive window is
reported rather than silently accepting a command.
