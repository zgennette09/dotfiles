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
    parser.add_argument("command", choices=["launch", "console", "sessions"])
    args = parser.parse_args()
    if args.command == "console":
        launch_terminal("codex", app_id="agent-desktop-console")
    elif args.command == "sessions":
        launch_terminal("codex", "agents")
    else:
        launch_terminal("codex")


if __name__ == "__main__":
    main()
