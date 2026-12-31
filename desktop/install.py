"""Install or remove only the version-controlled desktop integration."""
import argparse
from pathlib import Path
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


def managed_links(home=HOME):
    yield ROOT / "bin/agent-desktop", home / ".local/bin/agent-desktop"
    for skill in sorted((ROOT / "skills").iterdir()):
        if skill.is_dir():
            yield skill, home / ".agents/skills" / skill.name
            yield skill, home / ".claude/skills" / skill.name
            yield skill, home / ".gemini/config/skills" / skill.name
    for target in (".agents/AGENTS.md", ".codex/AGENTS.md", ".claude/CLAUDE.md"):
        yield ROOT / "instructions/AGENTS.md", home / target
    for name in ("agent-desktop.desktop", "agent-orchestration.desktop"):
        yield ROOT / "desktop" / name, home / ".local/share/applications" / name
    yield ROOT / "systemd/agent-desktop-crashes.service", home / ".config/systemd/user/agent-desktop-crashes.service"


def merge_bindings(current, block):
    if BEGIN in current and END in current:
        start = current.index(BEGIN)
        end = current.index(END, start) + len(END)
        return current[:start] + block + current[end:]
    if BEGIN in current or END in current:
        raise RuntimeError("Incomplete managed binding block")
    return current.rstrip() + ("\n\n" if current.strip() else "") + block + "\n" if block else current


def install_bindings(home=HOME):
    source = ROOT / "config/caelestia/hypr-user.lua"
    target = home / ".config/caelestia/hypr-user.lua"
    target.parent.mkdir(parents=True, exist_ok=True)
    current = target.read_text() if target.exists() else ""
    updated = merge_bindings(current, source.read_text().strip())
    if current != updated:
        target.write_text(updated)


def uninstall(home=HOME):
    from caelestia_overlay import uninstall as uninstall_overlay
    uninstall_overlay(target=home / ".config/quickshell/caelestia")
    unit = home / ".config/systemd/user/agent-desktop-crashes.service"
    if unit.is_symlink() and unit.resolve() == ROOT / "systemd/agent-desktop-crashes.service":
        subprocess.run(["systemctl", "--user", "disable", "--now", unit.name], check=True)
    for source, target in managed_links(home):
        if target.is_symlink() and target.resolve() == source.resolve():
            target.unlink()
    target = home / ".config/caelestia/hypr-user.lua"
    if target.is_file():
        current = target.read_text()
        updated = merge_bindings(current, "")
        if updated != current:
            target.write_text(updated)
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
    print("Managed integration removed. Reload Hyprland to remove its shortcuts.")


def install():
    for source, target in managed_links():
        link(source, target)
    install_bindings()
    from caelestia_overlay import install as install_overlay
    install_overlay()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uninstall", action="store_true", help="Remove managed integration links and bindings")
    args = parser.parse_args()
    uninstall() if args.uninstall else install()
