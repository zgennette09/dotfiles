pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import Caelestia.Config
import qs.services

Singleton {
    id: root

    property var snapshot: ({connected: false, running: 0, waiting: 0, recorded: 0, groups: [], quota: [], preferredProvider: "codex"})
    property bool available: false
    readonly property int running: available ? snapshot.running : 0
    readonly property int waiting: available ? snapshot.waiting : 0
    readonly property int recorded: available ? snapshot.recorded : 0
    readonly property string connectionText: !available ? "Status unavailable" :
        snapshot.connected ? (snapshot.historyAvailable ? "Shared Codex server connected" : "Shared server connected · history unavailable") : "Shared Codex server unavailable"

    Process {
        id: feed
        command: [Quickshell.env("HOME") + "/.local/bin/agent-desktop", "shell-status"]
        running: true
        stdout: SplitParser {
            onRead: data => {
                try {
                    const next = JSON.parse(data);
                    if (next.error) {
                        root.available = false;
                        return;
                    }
                    if (JSON.stringify(next) !== JSON.stringify(root.snapshot))
                        root.snapshot = next;
                    root.available = true;
                    freshness.restart();
                } catch (error) {
                    root.available = false;
                }
            }
        }
        onExited: {
            root.available = false;
            retry.restart();
        }
    }

    Timer {
        id: retry
        interval: 5000
        onTriggered: if (!feed.running) feed.running = true
    }

    Timer {
        id: freshness
        interval: 15000
        onTriggered: root.available = false
    }

    InternalIpc.Handler {
        target: "agents"

        function status(): string {
            return JSON.stringify({available: root.available, connected: root.snapshot.connected,
                running: root.running, waiting: root.waiting, recorded: root.recorded,
                groups: root.available ? root.snapshot.groups.length : 0,
                quotaWindows: root.available ? root.snapshot.quota.length : 0,
                antigravityUsage: root.available && root.snapshot.agyQuotaAvailable,
                antigravitySessions: root.available && root.snapshot.agySessionsAvailable,
                preferredProvider: root.available ? root.snapshot.preferredProvider : "codex"});
        }

        function open(): void {
            const state = ShellState.forActive();
            if (!state)
                return;
            const bar = ShellState.componentsForActive()?.bar;
            const config = bar ? bar.Config.dashboard : GlobalConfig.dashboard;
            if (!config.enabled) {
                root.openOverview();
                return;
            }
            state.dashboardTab = [config.showDashboard, config.showMedia,
                config.showPerformance, config.showWeather].filter(value => value).length;
            state.dashboard = true;
        }
    }

    function openOverview(): void {
        Quickshell.execDetached([Quickshell.env("HOME") + "/.local/bin/agent-desktop", "dashboard"]);
    }

    function launch(command: string, provider: string): void {
        Quickshell.execDetached([Quickshell.env("HOME") + "/.local/bin/agent-desktop", command, "--agent", provider]);
    }

    function openSwarm(session: string): void {
        const args = [Quickshell.env("HOME") + "/.local/bin/agent-desktop", "orchestration"];
        if (session && /^(?:[A-Za-z0-9_-]{1,100}|bridge:[0-9a-f]{16}|agy:[0-9a-fA-F-]{36})$/.test(session))
            args.push("--session", session);
        Quickshell.execDetached(args);
    }
}
