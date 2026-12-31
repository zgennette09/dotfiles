"""Configure a reversible same-PC SSH host for Codex Desktop.

The private key stays in ~/.ssh. The existing SSH daemon and its settings are
untouched. The authorized key is restricted to connections from 127.0.0.1.
"""
import argparse
import getpass
import json
import os
from pathlib import Path
import subprocess
import tempfile

HOME = Path.home()
SSH = HOME / ".ssh"
ALIAS = "agent-desktop-local"
KEY = SSH / "id_agent_desktop_loopback"
KNOWN_HOSTS = SSH / "agent-desktop-loopback-known_hosts"
CONFIG = SSH / "config"
AUTHORIZED = SSH / "authorized_keys"
HOST_PUBLIC_KEY = Path("/etc/ssh/ssh_host_ed25519_key.pub")
BEGIN = "# agent-desktop-local:begin"
END = "# agent-desktop-local:end"
KEY_COMMENT = "agent-desktop-loopback"
RESTRICTIONS = 'from="127.0.0.1",no-agent-forwarding,no-X11-forwarding,no-user-rc'


def read(path):
    return path.read_text() if path.exists() else ""


def write_private(path, text):
    if path.is_symlink():
        raise RuntimeError(f"Refusing to replace symlink {path}")
    descriptor, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def merge_config(current, block):
    if BEGIN in current and END in current:
        start = current.index(BEGIN)
        end = current.index(END, start) + len(END)
        return current[:start] + block + current[end:]
    if BEGIN in current or END in current:
        raise RuntimeError("Incomplete Agent Desktop configuration block")
    if not block:
        return current
    # OpenSSH first value wins. A prepended exact host avoids inheritance from
    # preceding wildcard entries while leaving the original SSH config intact.
    return block + "\n\n" + current


def ssh_config():
    return "\n".join([
        BEGIN,
        f"Host {ALIAS}",
        "    HostName 127.0.0.1",
        "    Port 22",
        f"    User {getpass.getuser()}",
        f"    IdentityFile {KEY}",
        "    IdentitiesOnly yes",
        "    BatchMode yes",
        "    StrictHostKeyChecking yes",
        f"    UserKnownHostsFile {KNOWN_HOSTS}",
        "    HostKeyAlgorithms ssh-ed25519",
        "    ForwardAgent no",
        "    ForwardX11 no",
        END,
    ])


def authorization(public_key):
    pieces = public_key.strip().split()
    if len(pieces) < 2 or pieces[0] != "ssh-ed25519":
        raise RuntimeError("Unexpected Agent Desktop public key format")
    return f"{RESTRICTIONS} {pieces[0]} {pieces[1]} {KEY_COMMENT}"


def install():
    if not HOST_PUBLIC_KEY.is_file():
        raise RuntimeError("Existing local SSH host public key not found")
    SSH.mkdir(mode=0o700, exist_ok=True)
    current = read(CONFIG)
    if BEGIN not in current:
        for line in current.splitlines():
            fields = line.split()
            if fields and fields[0].lower() == "host" and ALIAS in fields[1:]:
                raise RuntimeError(f"SSH alias {ALIAS} already exists outside our managed block")
    # Refuse to reuse a partial or unrelated key pair.
    public = KEY.with_suffix(".pub")
    if not KEY.exists() and not public.exists():
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", KEY_COMMENT,
                        "-f", str(KEY)], check=True)
    elif not KEY.is_file() or not public.is_file():
        raise RuntimeError("Incomplete dedicated Agent Desktop SSH key pair")
    elif not read(public).strip().endswith(" " + KEY_COMMENT):
        raise RuntimeError("Dedicated SSH key path belongs to another key")
    KEY.chmod(0o600)
    local_key = HOST_PUBLIC_KEY.read_text().split()
    if len(local_key) < 2 or local_key[0] != "ssh-ed25519":
        raise RuntimeError("Unexpected SSH server host key format")
    expected = f"127.0.0.1 {local_key[0]} {local_key[1]}\n"
    if KNOWN_HOSTS.exists() and read(KNOWN_HOSTS) != expected:
        raise RuntimeError("Pinned SSH host key changed; review local host key before updating")
    write_private(KNOWN_HOSTS, expected)
    current = read(AUTHORIZED)
    entry = authorization(read(public))
    if entry not in current.splitlines():
        # A key with this comment but different restrictions needs manual review.
        if any(line.rstrip().endswith(" " + KEY_COMMENT) for line in current.splitlines()):
            raise RuntimeError("Existing Agent Desktop key authorization differs")
        write_private(AUTHORIZED, current + ("\n" if current and not current.endswith("\n") else "") + entry + "\n")
    write_private(CONFIG, merge_config(read(CONFIG), ssh_config()))
    print(f"Installed loopback SSH alias {ALIAS}")


def verify():
    remote = (
        'export PATH="$HOME/.local/bin:$PATH"; '
        'codex app-server daemon version'
    )
    result = subprocess.run(["ssh", "-o", "ConnectTimeout=5", ALIAS, remote],
                            text=True, capture_output=True, timeout=15, check=True)
    status = json.loads(result.stdout.strip().splitlines()[-1])
    if status.get("status") != "running":
        raise RuntimeError("The SSH host does not report a running shared Codex daemon")
    local = subprocess.run(["codex", "app-server", "daemon", "version"], text=True,
                           capture_output=True, timeout=10, check=True)
    local_status = json.loads(local.stdout.strip().splitlines()[-1])
    if (local_status.get("status") != "running"
            or status.get("socketPath") != local_status.get("socketPath")
            or status.get("appServerVersion") != local_status.get("appServerVersion")):
        raise RuntimeError("SSH connection did not report the same local daemon")
    print("Same-PC SSH authentication and shared daemon verified")
    print("App-server version:", status.get("appServerVersion", "unknown"))
    print("Control socket:", status.get("socketPath", "unknown"))


def uninstall():
    public = KEY.with_suffix(".pub")
    if public.is_file() and read(public).strip().endswith(" " + KEY_COMMENT):
        entry = authorization(read(public))
        current = read(AUTHORIZED)
        lines = current.splitlines(keepends=True)
        updated = "".join(line for line in lines if line.rstrip("\r\n") != entry)
        if current != updated:
            write_private(AUTHORIZED, updated)
        KEY.unlink(missing_ok=True)
        public.unlink()
        KNOWN_HOSTS.unlink(missing_ok=True)
    current = read(CONFIG)
    updated = merge_config(current, "")
    if current != updated:
        write_private(CONFIG, updated)
    print("Removed Agent Desktop loopback authorization and configuration")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "verify", "open", "uninstall"])
    args = parser.parse_args()
    if args.action == "install":
        install()
        verify()
    elif args.action == "verify":
        verify()
    elif args.action == "open":
        subprocess.Popen(["xdg-open", f"codex://settings/connections/ssh/add?name={ALIAS}"],
                         start_new_session=True)
    else:
        uninstall()


if __name__ == "__main__":
    main()
