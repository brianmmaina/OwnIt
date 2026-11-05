"""An O_EXCL lock file for the shared dir (NFR-4).

Moved out of the ledger when the ledger went away (docs/FLOW.md): the core is
the only writer of scoping.md and commits/<sha>.md, and two CLI calls (say, a
verdict and a steer) can still race. A writer killed while holding the lock
leaves it behind; it is cleared at once when its pid is gone (POSIX) or once
it is older than STALE_AFTER (every platform).

write_atomic() and read_json() are how the core writes and reads its files there.
"""

import json
import os
import socket
import time
from contextlib import contextmanager

from explain.errors import EXIT_STALE, ExplainError

LOCK_FILE = "explain.lock"
LOCK_TIMEOUT = 5.0  # seconds a writer waits for the lock before exit 3
STALE_AFTER = 30.0  # a lock older than this was left by a crashed writer
_POLL = 0.02


def lock_path(directory: str) -> str:
    return os.path.join(directory, LOCK_FILE)


def _holder_is_dead(lock: str) -> bool:
    """True when the lock names a process on this host that no longer exists.

    POSIX only: on Windows os.kill(pid, 0) would terminate the process, so a
    crashed writer's lock there is cleared by age (STALE_AFTER) instead.
    """
    if os.name == "nt":
        return False
    try:
        with open(lock, encoding="utf-8") as fh:
            holder = json.load(fh)
        pid, host = int(holder["pid"]), holder["host"]
    except (OSError, ValueError, KeyError, TypeError):
        return False  # unreadable or half-written lock: fall back to age
    if host != socket.gethostname():
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False  # exists, owned by someone else
    return False


def _clear_if_stale(lock: str) -> bool:
    """Remove a lock left by a crashed writer; True if it was removed."""
    try:
        age = time.time() - os.path.getmtime(lock)
    except FileNotFoundError:
        return True  # released between our attempt and this check
    if age <= STALE_AFTER and not _holder_is_dead(lock):
        return False
    try:
        os.remove(lock)
    except FileNotFoundError:
        pass
    except PermissionError:
        return False  # Windows: another process has it open right now
    return True


@contextmanager
def locked(directory: str):
    """Hold `<directory>/explain.lock`; EXIT_STALE after LOCK_TIMEOUT."""
    os.makedirs(directory, exist_ok=True)
    lock = lock_path(directory)
    deadline = time.monotonic() + LOCK_TIMEOUT
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            break
        except (FileExistsError, PermissionError):
            # PermissionError: Windows reports a lock being deleted this way
            if _clear_if_stale(lock):
                continue
            if time.monotonic() >= deadline:
                raise ExplainError(
                    EXIT_STALE,
                    f"locked by another explain process ({lock}); retry in a moment",
                ) from None
            time.sleep(_POLL)
    try:
        os.write(fd, json.dumps({"pid": os.getpid(), "host": socket.gethostname()}).encode("utf-8"))
        os.close(fd)
        yield
    finally:
        try:
            os.remove(lock)
        except FileNotFoundError:
            pass


def write_atomic(path: str, text: str) -> None:
    """Write UTF-8 text with LF endings to a temp file, then swap it in, so a reader never sees half a file."""
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(path + ".tmp", path)


def read_json(path: str):
    """The parsed JSON file, or None when it is missing or not valid JSON."""
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, ValueError):
        return None
