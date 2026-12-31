"""Install the integration without replacing unmanaged user configuration."""
import argparse
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home()
BEGIN = "-- agentic-desktop:begin"
END = "-- agentic-desktop:end"


def link(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_symlink() and target.resolve() == source.resolve():
        return
    if target.exists() or target.is_symlink():
        print(f"Preserved existing {target}; merge manually if needed")
        return
    target.symlink_to(source)


def install_bindings():
    source = ROOT / "config/caelestia/hypr-user.lua"
    target = HOME / ".config/caelestia/hypr-user.lua"
    target.parent.mkdir(parents=True, exist_ok=True)
    current = target.read_text() if target.exists() else ""
    block = source.read_text().strip()
    if BEGIN in current and END in current:
        start = current.index(BEGIN)
        end = current.index(END, start) + len(END)
        updated = current[:start] + block + current[end:]
    elif BEGIN in current or END in current:
        raise RuntimeError(f"Incomplete managed block in {target}")
    else:
        updated = current.rstrip() + "\n\n" + block + "\n"
    if current != updated:
        target.write_text(updated)


def install():
    link(ROOT / "bin/agent-desktop", HOME / ".local/bin/agent-desktop")
    for skill in sorted((ROOT / "skills").iterdir()):
        if skill.is_dir():
            link(skill, HOME / ".agents/skills" / skill.name)
            link(skill, HOME / ".claude/skills" / skill.name)
    link(ROOT / "instructions/AGENTS.md", HOME / ".agents/AGENTS.md")
    link(ROOT / "instructions/AGENTS.md", HOME / ".codex/AGENTS.md")
    link(ROOT / "instructions/AGENTS.md", HOME / ".claude/CLAUDE.md")
    install_bindings()
    link(ROOT / "desktop/agent-orchestration.desktop",
         HOME / ".local/share/applications/agent-orchestration.desktop")
    link(ROOT / "desktop/agent-desktop.desktop",
         HOME / ".local/share/applications/agent-desktop.desktop")
    link(ROOT / "systemd/agent-desktop-crashes.service",
         HOME / ".config/systemd/user/agent-desktop-crashes.service")


if __name__ == "__main__":
    install()
