"""Private, shared status snapshots written atomically by the shell collector."""
import json
import os
from pathlib import Path
import stat
import tempfile
import time

MAX_BYTES = 8 * 1024 * 1024
MAX_AGE = 15


def cache_path():
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        return None
    directory = Path(runtime)
    try:
        info = directory.stat()
    except OSError:
        return None
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        return None
    return directory / "agent-desktop-status.json"


def write_snapshot(snapshot, path=None):
    path = path or cache_path()
    if path is None:
        return
    payload = json.dumps(snapshot, ensure_ascii=True, separators=(",", ":")).encode()
    if len(payload) > MAX_BYTES:
        raise ValueError("Agent status snapshot exceeds size limit")
    descriptor, temporary = tempfile.mkstemp(prefix=".agent-desktop-status-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def read_snapshot(path=None, now=None):
    path = path or cache_path()
    if path is None:
        return None
    now = time.time() if now is None else now
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or info.st_size > MAX_BYTES
                    or not 0 <= now - info.st_mtime <= MAX_AGE):
                return None
            data = json.loads(stream.read(MAX_BYTES + 1))
        if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
            return None
        if not isinstance(data.get("quota"), list) or not isinstance(data.get("errors"), list):
            return None
        return data
    except (OSError, ValueError, TypeError):
        return None
