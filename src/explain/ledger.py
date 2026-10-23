"""Append-only ledger: <git-common-dir>/explain/ledger.jsonl (NFR-2).

Location pattern from git-signoff's practice-session record (attest.py 1454-1536):
state in the git common dir is shared by every linked worktree.

Rules (docs/CONTRACT.md section 2): one JSON object per line, appended under
an O_EXCL lock file; a writer killed mid-append leaves at most one torn last
line, which read() skips and the next append() truncates; any other bad line
is corruption.

Where this fits: read and append are S1 (Brian); fold's batches, verdicts and
resets are S2 (Brian). Every command writes its event with append() and reads
the current state with fold(read()): `plan rev` (S1), next / commit / verdict /
steer / status (S2), the MCP tools (S3), the explainer (S4). The VS Code panel
gets the same fold through `explain status --json`.
"""

import json
import os
import socket
import time
from contextlib import contextmanager

from explain.errors import EXIT_GIT, EXIT_STALE, EXIT_USAGE, ExplainError, utc_now

EVENT_TYPES = (
    "plan_revised", "step_started", "step_committed", "batch_closed",
    "checks_ran", "explained", "verdict", "steer", "reset",
)

LEDGER_DIR = "explain"
LEDGER_FILE = "ledger.jsonl"
LOCK_FILE = "ledger.lock"
LOCK_TIMEOUT = 5.0  # seconds a writer waits for the lock before exit 3
STALE_AFTER = 30.0  # a lock older than this was left by a crashed writer
_POLL = 0.02
_TAIL_CHUNK = 4096


def ledger_path(common_dir: str) -> str:
    return os.path.join(common_dir, LEDGER_DIR, LEDGER_FILE)


def _lock_path(common_dir: str) -> str:
    return os.path.join(common_dir, LEDGER_DIR, LOCK_FILE)


# --- lock --------------------------------------------------------------------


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
def _locked(common_dir: str):
    lock = _lock_path(common_dir)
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
                    f"ledger is locked by another explain process ({lock}); retry in a moment",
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


# --- reading and repairing ---------------------------------------------------


def _parses(raw: bytes) -> bool:
    try:
        return isinstance(json.loads(raw), dict)
    except ValueError:
        return False


def _last_line_start(fh, size: int) -> int:
    """Offset where the final line begins, ignoring a trailing newline."""
    end = size - 1  # skip the file's last byte (the final line's own newline, if any)
    while end > 0:
        start = max(0, end - _TAIL_CHUNK)
        fh.seek(start)
        chunk = fh.read(end - start)
        cut = chunk.rfind(b"\n")
        if cut != -1:
            return start + cut + 1
        end = start
    return 0


def _repair_tail(path: str) -> None:
    """Truncate a torn last line: no trailing newline, or not a JSON object.

    Called only under the lock, so no other writer is mid-append.
    """
    try:
        fh = open(path, "rb+")
    except FileNotFoundError:
        return
    with fh:
        size = fh.seek(0, os.SEEK_END)
        if size == 0:
            return
        start = _last_line_start(fh, size)
        fh.seek(start)
        last = fh.read()
        if last.endswith(b"\n") and _parses(last):
            return
        fh.truncate(start)
        fh.flush()
        os.fsync(fh.fileno())


def read(common_dir: str) -> list[dict]:
    """All complete events in file order; [] when there is no ledger yet."""
    path = ledger_path(common_dir)
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except FileNotFoundError:
        return []
    lines = data.split(b"\n")
    complete = lines[:-1]  # lines[-1] is b"" or a torn line with no newline: skipped
    events = []
    for number, raw in enumerate(complete, start=1):
        try:
            event = json.loads(raw)
        except ValueError:
            event = None
        if not isinstance(event, dict):
            if number == len(complete) and lines[-1] == b"":
                break  # torn last line that happened to end in a newline
            raise ExplainError(EXIT_GIT, f"{path}: line {number} is not a JSON event; the ledger is corrupt")
        events.append(event)
    return events


# --- writing -----------------------------------------------------------------


def append(common_dir: str, event: dict) -> None:
    """Append one event under the lock file (works on macOS, Linux, Windows).

    Fills in `v` and `t` when the caller leaves them out.
    """
    if event.get("type") not in EVENT_TYPES:
        raise ExplainError(EXIT_USAGE, f"unknown ledger event type {event.get('type')!r}")
    record = {"v": 1, "t": utc_now(), **event}
    data = (json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    path = ledger_path(common_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with _locked(common_dir):
        _repair_tail(path)
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o644)
        try:
            written = os.write(fd, data)  # one write per event (NFR-2)
            os.fsync(fd)
        finally:
            os.close(fd)
    if written != len(data):
        raise ExplainError(EXIT_GIT, f"{path}: short write ({written} of {len(data)} bytes); retry")


# --- fold --------------------------------------------------------------------


def fold(events: list[dict], session: str | None = None) -> dict:
    """Current state: steps, batches, verdicts, inbox (docs/CONTRACT.md section 2).

    With `session`, events of other sessions are skipped. Rules:
    - batch_closed adds the batch, or replaces it when a patched batch closes
      again with the same id and a new fingerprint; either way it is unverified.
    - a verdict counts only for the batch's current fingerprint: verify marks
      the batch and its steps verified, patch leaves it unverified, reject marks
      it rejected and puts the note in the inbox.
    - reset sends its steps back to planned and rejects every batch holding them.
    checks_ran and explained events don't change the state.
    """
    state: dict = {"session": session, "plan_rev": None, "steps": {}, "batches": [], "unverified": [], "inbox": []}
    batches: dict[str, dict] = {}  # batch id -> its entry in state["batches"]
    for event in events:
        # every linked worktree writes to this one ledger; keep only our session
        if session is not None and event.get("session", session) != session:
            continue
        kind = event.get("type")
        if kind == "plan_revised":
            # steps already in progress keep their state; new steps start planned
            state["session"] = event.get("session", state["session"])
            state["plan_rev"] = event["plan_rev"]
            numbers = [str(n) for n in event.get("steps", [])]
            state["steps"] = {n: state["steps"].get(n, "planned") for n in numbers}
        elif kind == "step_started":
            state["steps"][str(event["step"])] = "started"
        elif kind == "step_committed":
            state["steps"][str(event["step"])] = "committed"
        elif kind == "batch_closed":
            # written by commit every batch_size steps; the window counts these
            entry = {
                "batch": event["batch"],
                "steps": list(event["steps"]),
                "fingerprint": event["fingerprint"],
                "grade": event["grade"],
                "state": "unverified",
            }
            if event["batch"] in batches:
                # a patched batch closes again: same id, new fingerprint, reviewed afresh
                batches[event["batch"]].update(entry)
            else:
                batches[event["batch"]] = entry
                state["batches"].append(entry)
        elif kind == "verdict":
            batch = batches.get(event["batch"])
            if batch is None or batch["fingerprint"] != event["fingerprint"] or batch["state"] != "unverified":
                continue  # stale or repeated; verdict.record refuses these before they are written
            # patch needs no change here: the batch stays unverified until it closes again
            if event["action"] == "verify":
                batch["state"] = "verified"
                for n in batch["steps"]:
                    state["steps"][str(n)] = "verified"
            elif event["action"] == "reject":
                batch["state"] = "rejected"
                state["inbox"].append({"t": event.get("t"), "kind": "reject", "batch": batch["batch"],
                                       "text": event.get("note", "")})
        elif kind == "reset":
            # S6: after a reject, the work branch goes back to the last verified commit;
            # later batches built on the rejected one are dropped with it
            reset = set(event["steps"])
            for n in reset:
                state["steps"][str(n)] = "planned"
            for batch in state["batches"]:
                if batch["batch"] == event.get("batch") or (batch["state"] == "unverified" and reset & set(batch["steps"])):
                    batch["state"] = "rejected"
        elif kind == "steer":
            state["inbox"].append({"t": event.get("t"), "kind": "steer", "text": event["text"]})
    # oldest first: window.may_start_next waits on unverified[0]
    state["unverified"] = [b["batch"] for b in state["batches"] if b["state"] == "unverified"]
    return state
