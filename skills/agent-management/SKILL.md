---
name: agent-management
description: Inspect Codex sessions, task delegation, orchestration and Muse notifications on this desktop.
---
Use `codex agents` and the installed agent desktop tools for sessions and status. The existing Muse bridge at `~/agent-bridge/bridge.py` handles async delegation and cancellation. Respect its allowlist, concurrency and sandbox settings. Obtain quota through the authorized Codex app-server protocol when available; use the existing login. Never read or copy credential values. Use actual task and parent-child metadata, distinguish unknown status, and invoke notify-muse only when explicitly requested.

Use `agent-desktop bridge-status` for a local task summary, or `agent-desktop orchestration` to inspect delegation relationships. Existing Muse completion receipts appear in a dedicated dashboard tab; viewing a receipt does not send a notification.

For verified live monitoring use `agent-desktop launch` or `codex --remote unix://` to start a monitored session on the shared local daemon. Codex Desktop may use a private app-server; its threads remain recorded-only unless it uses the same daemon. No observer should resume, approve or interrupt another session to read its status.
