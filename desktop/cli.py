"""Desktop entry points; keep an interactive Codex session in Foot."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def launch_terminal(*arguments, app_id="agent-desktop-terminal", env=None):
    subprocess.Popen(["foot", "-a", app_id, "-T", "Agent desktop", *arguments],
                     start_new_session=True, env=env)


def selected_provider(requested="auto"):
    from providers import choose_provider
    from snapshot_cache import read_snapshot
    return choose_provider(requested, read_snapshot())


def start_monitored(sessions=False):
    socket_path = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "app-server-control/app-server-control.sock"
    if not socket_path.is_socket():
        subprocess.run(["codex", "app-server", "daemon", "start"], check=True)
    command = ["codex", "agents", "--remote", "unix://"] if sessions else ["codex", "--remote", "unix://"]
    os.execvp(command[0], command)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["launch", "console", "sessions", "diagnose", "watch-crashes", "dashboard", "orchestration", "bridge-status", "monitored-client", "monitored-sessions", "shell-status", "dashboard-status", "activity", "antigravity-app"])
    parser.add_argument("--agent", choices=["auto", "codex", "antigravity"], default="auto",
                        help="Select the agent for a new session or diagnostic")
    parser.add_argument("--session", help="Select an orchestration root session")
    parser.add_argument("--pid", help="Numeric PID for a recent crash")
    args = parser.parse_args()
    if args.command == "diagnose":
        from diagnostics import diagnose
        diagnose(args.pid, selected_provider(args.agent))
    elif args.command == "bridge-status":
        import json
        from bridge import read_bridge
        print(json.dumps(read_bridge(), indent=2))
    elif args.command in ("shell-status", "dashboard-status"):
        from shell_status import stream
        return stream(full=args.command == "dashboard-status")
    elif args.command == "activity":
        import json
        import re
        from sources import read_activity
        if not args.session or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", args.session):
            parser.error("Activity requires a valid Codex session identifier")
        activity, changed = read_activity(args.session)
        print(json.dumps({"activity": activity, "changed": changed}))
    elif args.command == "watch-crashes":
        from diagnostics import watch
        return watch()
    elif args.command in ("dashboard", "orchestration"):
        from dashboard import main as dashboard_main
        if args.session:
            import re
            if not re.fullmatch(r"(?:[A-Za-z0-9_-]{1,100}|bridge:[0-9a-f]{16}|agy:[0-9a-fA-F-]{36})", args.session):
                parser.error("Invalid session identifier")
        return dashboard_main(args.command, args.session)
    elif args.command in ("monitored-client", "monitored-sessions"):
        start_monitored(sessions=args.command == "monitored-sessions")
    elif args.command == "antigravity-app":
        subprocess.Popen(["antigravity"], start_new_session=True)
    else:
        app_id = "agent-desktop-console" if args.command == "console" else "agent-desktop-terminal"
        if selected_provider(args.agent) == "antigravity":
            from antigravity import subscription_env
            from providers import antigravity_command
            launch_terminal(*antigravity_command(sessions=args.command == "sessions"),
                            app_id=app_id, env=subscription_env())
        else:
            command = "monitored-sessions" if args.command == "sessions" else "monitored-client"
            launch_terminal(sys.executable, str(Path(__file__).resolve()), command, app_id=app_id)


if __name__ == "__main__":
    sys.exit(main())
