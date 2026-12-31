"""Desktop entry points; keep an interactive Codex session in Foot."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def launch_terminal(*arguments, app_id="agent-desktop-terminal"):
    subprocess.Popen(["foot", "-a", app_id, "-T", "Agent desktop", *arguments],
                     start_new_session=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["launch", "console", "sessions", "diagnose", "watch-crashes", "dashboard", "orchestration", "bridge-status"])
    parser.add_argument("--session", help="Select an orchestration root session")
    parser.add_argument("--pid", help="Numeric PID for a recent crash")
    args = parser.parse_args()
    if args.command == "diagnose":
        from diagnostics import diagnose
        diagnose(args.pid)
    elif args.command == "bridge-status":
        import json
        from bridge import read_bridge
        print(json.dumps(read_bridge(), indent=2))
    elif args.command == "watch-crashes":
        from diagnostics import watch
        return watch()
    elif args.command in ("dashboard", "orchestration"):
        from dashboard import main as dashboard_main
        if args.session:
            import re
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", args.session):
                parser.error("Invalid session identifier")
        return dashboard_main(args.command, args.session)
    elif args.command == "console":
        launch_terminal("codex", app_id="agent-desktop-console")
    elif args.command == "sessions":
        launch_terminal("codex", "agents")
    else:
        launch_terminal("codex")


if __name__ == "__main__":
    sys.exit(main())
