"""Build a user-owned Caelestia overlay from the currently installed shell.

Caelestia 2.7 has no public custom bar entry/dashboard-tab registration API.
Generate only the needed changes; preserve packaged sources and user settings.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path("/etc/xdg/quickshell/caelestia")
TARGET = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "quickshell/caelestia"
MARKER = ".agent-desktop-overlay.json"

BAR_MODEL = "values: root.Config.bar.entries.values.filter(e => e.enabled)"
BAR_MODEL_PATCH = """values: {
                const enabled = root.Config.bar.entries.values.filter(e => e.enabled);
                const index = enabled.findIndex(entry => entry.id === "statusIcons");
                enabled.splice(index < 0 ? enabled.length : index, 0, {id: "agentDesktop", enabled: true});
                return enabled;
            }"""
BAR_DELEGATE = '''            DelegateChoice {
                roleValue: "statusIcons"'''
BAR_DELEGATE_PATCH = '''            DelegateChoice {
                roleValue: "agentDesktop"
                delegate: EntryWrapper {
                    AgentIndicator {
                        screenState: root.screenState
                    }
                }
            }
''' + BAR_DELEGATE
TAB_ENTRY = '''                enabled: Config.dashboard.showWeather
            }
        ];'''
TAB_ENTRY_PATCH = '''                enabled: Config.dashboard.showWeather
            },
            {
                component: agentsComponent,
                iconName: "account_tree",
                text: Tr.tr("Agents"),
                enabled: true
            }
        ];'''
TAB_COMPONENT = '''            Component {
                id: weatherComponent

                WeatherTab {}
            }'''
TAB_COMPONENT_PATCH = TAB_COMPONENT + '''

            Component {
                id: agentsComponent

                AgentsTab {}
            }'''


def replace_once(path, text, replacement):
    data = path.read_text()
    if data.count(text) != 1:
        raise RuntimeError(f"Caelestia layout changed in {path.name}; update the overlay patch before installing")
    path.write_text(data.replace(text, replacement, 1))


def digest_tree(directory):
    return {
        str(path.relative_to(directory)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.rglob("*"))
        if path.is_file() and path.name != MARKER
    }


def check_owned(target):
    if target.is_symlink() or not target.is_dir():
        raise RuntimeError(f"Refusing to replace non-managed Quickshell config {target}")
    marker = target / MARKER
    if not marker.is_file():
        raise RuntimeError(f"Existing Caelestia user config is not managed by Agent Desktop: {target}")
    data = json.loads(marker.read_text())
    if data.get("files") != digest_tree(target):
        raise RuntimeError(f"Local edits detected in {target}; preserve them before regenerating the overlay")


def generate(source, destination):
    shutil.copytree(source, destination)
    bar = destination / "modules/bar/Bar.qml"
    dashboard = destination / "modules/dashboard/Content.qml"
    replace_once(bar, BAR_MODEL, BAR_MODEL_PATCH)
    replace_once(bar, BAR_DELEGATE, BAR_DELEGATE_PATCH)
    replace_once(dashboard, TAB_ENTRY, TAB_ENTRY_PATCH)
    replace_once(dashboard, TAB_COMPONENT, TAB_COMPONENT_PATCH)
    for name, relative in [
        ("AgentStatus.qml", "services/AgentStatus.qml"),
        ("AgentIndicator.qml", "modules/bar/components/AgentIndicator.qml"),
        ("AgentsTab.qml", "modules/dashboard/AgentsTab.qml"),
    ]:
        target = destination / relative
        if target.exists():
            raise RuntimeError(f"Upstream already provides {relative}; review before replacing it")
        shutil.copyfile(ROOT / "desktop/caelestia" / name, target)
    (destination / MARKER).write_text(json.dumps({"files": digest_tree(destination)}, indent=2))


def install(source=SOURCE, target=TARGET):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() or target.is_symlink():
        check_owned(target)
    with tempfile.TemporaryDirectory(prefix=".agent-desktop-build-", dir=target.parent) as temporary:
        candidate = Path(temporary) / "caelestia"
        generate(source, candidate)
        old = Path(temporary) / "previous"
        if target.exists():
            target.rename(old)
        try:
            candidate.rename(target)
        except BaseException:
            if old.exists():
                old.rename(target)
            raise
    print(f"Caelestia agent overlay installed at {target}")


def uninstall(target=TARGET):
    if target.exists() or target.is_symlink():
        check_owned(target)
        shutil.rmtree(target)
        print(f"Removed managed Caelestia overlay from {target}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "uninstall", "build"])
    parser.add_argument("--target", type=Path, default=TARGET)
    args = parser.parse_args()
    if args.action == "build":
        generate(SOURCE, args.target)
    elif args.action == "install":
        install(target=args.target)
    else:
        uninstall(target=args.target)


if __name__ == "__main__":
    main()
