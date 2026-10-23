"""Ledger: append under a lock, read, repair a torn tail, fold (docs/CONTRACT.md section 2)."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from explain import ledger
from explain.errors import EXIT_GIT, EXIT_STALE, EXIT_USAGE, ExplainError

SRC = str(Path(__file__).resolve().parents[1] / "src")


def lines(common_dir) -> list[bytes]:
    return Path(ledger.ledger_path(str(common_dir))).read_bytes().splitlines(keepends=True)


def steer(text: str) -> dict:
    return {"type": "steer", "session": "s", "text": text}


def spawn(code: str) -> subprocess.Popen:
    env = {**os.environ, "PYTHONPATH": SRC}
    return subprocess.Popen([sys.executable, "-c", code], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


# --- basics ------------------------------------------------------------------


def test_read_without_ledger_is_empty(tmp_path):
    assert ledger.read(str(tmp_path)) == []


def test_append_then_read(tmp_path):
    """NFR-2: events come back in order, one JSON object per line, with v and t filled in."""
    ledger.append(str(tmp_path), {"type": "plan_revised", "session": "s", "plan_rev": "sha256:aa", "steps": [0, 1]})
    ledger.append(str(tmp_path), steer("use the helper"))
    events = ledger.read(str(tmp_path))
    assert [e["type"] for e in events] == ["plan_revised", "steer"]
    assert all(e["v"] == 1 and e["t"].endswith("Z") for e in events)
    assert all(raw.endswith(b"\n") for raw in lines(tmp_path))
    assert not os.path.exists(ledger._lock_path(str(tmp_path)))


def test_caller_fields_are_kept(tmp_path):
    ledger.append(str(tmp_path), {**steer("x"), "t": "2026-10-19T12:00:00Z"})
    assert ledger.read(str(tmp_path))[0]["t"] == "2026-10-19T12:00:00Z"


def test_unknown_event_type_is_refused(tmp_path):
    with pytest.raises(ExplainError) as info:
        ledger.append(str(tmp_path), {"type": "approve"})
    assert info.value.code == EXIT_USAGE


def test_non_ascii_text_round_trips(tmp_path):
    ledger.append(str(tmp_path), steer("units: kg·m⁻² — not hPa"))
    assert ledger.read(str(tmp_path))[0]["text"] == "units: kg·m⁻² — not hPa"


# --- torn lines and corruption -----------------------------------------------


def test_torn_last_line_is_skipped_then_repaired(tmp_path):
    """NFR-2: a writer killed mid-append loses only its own event."""
    ledger.append(str(tmp_path), steer("one"))
    with open(ledger.ledger_path(str(tmp_path)), "ab") as fh:
        fh.write(b'{"v":1,"type":"steer","te')  # no newline: the writer died here
    assert [e["text"] for e in ledger.read(str(tmp_path))] == ["one"]
    ledger.append(str(tmp_path), steer("two"))
    assert [e["text"] for e in ledger.read(str(tmp_path))] == ["one", "two"]
    assert len(lines(tmp_path)) == 2


def test_unparseable_last_line_with_newline_is_skipped_then_repaired(tmp_path):
    ledger.append(str(tmp_path), steer("one"))
    with open(ledger.ledger_path(str(tmp_path)), "ab") as fh:
        fh.write(b"garbage\n")
    assert len(ledger.read(str(tmp_path))) == 1
    ledger.append(str(tmp_path), steer("two"))
    assert [e["text"] for e in ledger.read(str(tmp_path))] == ["one", "two"]


def test_torn_only_line_is_repaired(tmp_path):
    os.makedirs(os.path.dirname(ledger.ledger_path(str(tmp_path))))
    Path(ledger.ledger_path(str(tmp_path))).write_bytes(b'{"v":1,"ty')
    assert ledger.read(str(tmp_path)) == []
    ledger.append(str(tmp_path), steer("first"))
    assert [e["text"] for e in ledger.read(str(tmp_path))] == ["first"]


def test_long_last_line_is_found(tmp_path):
    """The tail scan reads backwards in chunks; a line longer than one chunk still repairs correctly."""
    ledger.append(str(tmp_path), steer("x" * (3 * ledger._TAIL_CHUNK)))
    with open(ledger.ledger_path(str(tmp_path)), "ab") as fh:
        fh.write(b'{"torn":')
    ledger.append(str(tmp_path), steer("after"))
    assert [len(e["text"]) for e in ledger.read(str(tmp_path))] == [3 * ledger._TAIL_CHUNK, 5]


def test_bad_line_in_the_middle_is_corruption(tmp_path):
    ledger.append(str(tmp_path), steer("one"))
    with open(ledger.ledger_path(str(tmp_path)), "ab") as fh:
        fh.write(b"not json\n")
    ledger.append(str(tmp_path), steer("two"))  # repairs the tail: removes "not json"
    with open(ledger.ledger_path(str(tmp_path)), "ab") as fh:
        fh.write(b"[1, 2]\n")
        fh.write(b'{"v":1,"type":"steer","text":"three"}\n')
    with pytest.raises(ExplainError) as info:
        ledger.read(str(tmp_path))
    assert info.value.code == EXIT_GIT
    assert "line 3" in str(info.value)


# --- the lock ----------------------------------------------------------------


def test_busy_lock_times_out_with_exit_3(tmp_path, monkeypatch):
    """NFR-4: a live lock is respected; the writer gives up with exit 3, not a hang."""
    monkeypatch.setattr(ledger, "LOCK_TIMEOUT", 0.2)
    lock = ledger._lock_path(str(tmp_path))
    os.makedirs(os.path.dirname(lock))
    Path(lock).write_text(json.dumps({"pid": os.getpid(), "host": "elsewhere"}))
    with pytest.raises(ExplainError) as info:
        ledger.append(str(tmp_path), steer("blocked"))
    assert info.value.code == EXIT_STALE
    assert ledger.read(str(tmp_path)) == []
    assert os.path.exists(lock)  # someone else's lock is never removed


def test_old_lock_is_cleared(tmp_path):
    """A lock older than STALE_AFTER was left by a crashed writer (the Windows path)."""
    lock = ledger._lock_path(str(tmp_path))
    os.makedirs(os.path.dirname(lock))
    Path(lock).write_text("{}")
    old = time.time() - ledger.STALE_AFTER - 5
    os.utime(lock, (old, old))
    ledger.append(str(tmp_path), steer("after crash"))
    assert len(ledger.read(str(tmp_path))) == 1


@pytest.mark.skipif(os.name == "nt", reason="dead-pid detection is POSIX only; Windows clears by age")
def test_lock_of_a_dead_writer_is_cleared_at_once(tmp_path):
    proc = spawn("pass")
    proc.wait()
    lock = ledger._lock_path(str(tmp_path))
    os.makedirs(os.path.dirname(lock))
    Path(lock).write_text(json.dumps({"pid": proc.pid, "host": ledger.socket.gethostname()}))
    ledger.append(str(tmp_path), steer("after crash"))
    assert len(ledger.read(str(tmp_path))) == 1


def test_concurrent_writers_never_interleave(tmp_path):
    """NFR-2, NFR-4: four processes appending at once give 4 x 50 whole lines."""
    code = (
        "import sys\nfrom explain import ledger\n"
        "for i in range(50):\n"
        "    ledger.append(sys.argv[1], {'type': 'steer', 'session': 's', 'text': sys.argv[2] + str(i)})\n"
    )
    env = {**os.environ, "PYTHONPATH": SRC}
    procs = [subprocess.Popen([sys.executable, "-c", code, str(tmp_path), f"w{n}-"], env=env, stderr=subprocess.PIPE)
             for n in range(4)]
    for proc in procs:
        _, err = proc.communicate(timeout=120)
        assert proc.returncode == 0, err.decode()
    texts = [e["text"] for e in ledger.read(str(tmp_path))]
    assert sorted(texts) == sorted(f"w{n}-{i}" for n in range(4) for i in range(50))
    for n in range(4):  # each writer's own events stay in order
        assert [t for t in texts if t.startswith(f"w{n}-")] == [f"w{n}-{i}" for i in range(50)]


def test_killed_writer_loses_nothing(tmp_path, monkeypatch):
    """S1 demo (NFR-2): kill a writer mid-stream; every complete event survives and writing resumes."""
    writer = spawn(
        "import sys, itertools\nfrom explain import ledger\n"
        "for i in itertools.count():\n"
        f"    ledger.append({str(tmp_path)!r}, {{'type': 'steer', 'session': 's', 'text': 'n' + str(i)}})\n"
    )
    deadline = time.monotonic() + 60
    while len(ledger.read(str(tmp_path))) < 50:
        assert writer.poll() is None, writer.stderr.read().decode()
        assert time.monotonic() < deadline, "writer too slow"
        time.sleep(0.01)
    writer.kill()  # SIGKILL on POSIX, TerminateProcess on Windows: no cleanup runs
    writer.wait()

    survived = [e["text"] for e in ledger.read(str(tmp_path))]
    assert survived == [f"n{i}" for i in range(len(survived))]  # no gaps, no duplicates

    # The writer may have died holding the lock. POSIX clears it by pid at once; on
    # Windows it clears by age, so shorten the age here rather than wait 30 s.
    monkeypatch.setattr(ledger, "STALE_AFTER", 0.5)
    time.sleep(0.6)
    ledger.append(str(tmp_path), steer("after kill"))
    assert [e["text"] for e in ledger.read(str(tmp_path))] == survived + ["after kill"]


# --- fold --------------------------------------------------------------------


def test_fold_plan_steps_and_inbox():
    """CONTRACT section 2 fold shape, for the events S1 produces."""
    state = ledger.fold([
        {"type": "plan_revised", "session": "tags", "plan_rev": "sha256:a", "steps": [0, 1, 2]},
        {"type": "step_started", "step": 0},
        {"type": "step_committed", "step": 0, "commit": "c0"},
        {"type": "step_started", "step": 1},
        {"type": "steer", "t": "2026-10-23T10:00:00Z", "text": "use the helper"},
    ])
    assert state["session"] == "tags"
    assert state["plan_rev"] == "sha256:a"
    assert state["steps"] == {"0": "committed", "1": "started", "2": "planned"}
    assert state["inbox"] == [{"t": "2026-10-23T10:00:00Z", "kind": "steer", "text": "use the helper"}]
    assert state["batches"] == [] and state["unverified"] == []


def test_fold_new_revision_keeps_progress_and_adds_steps():
    state = ledger.fold([
        {"type": "plan_revised", "session": "tags", "plan_rev": "sha256:a", "steps": [0, 1]},
        {"type": "step_committed", "step": 0, "commit": "c0"},
        {"type": "plan_revised", "session": "tags", "plan_rev": "sha256:b", "steps": [0, 1, 2]},
    ])
    assert state["plan_rev"] == "sha256:b"
    assert state["steps"] == {"0": "committed", "1": "planned", "2": "planned"}


def test_fold_of_nothing():
    assert ledger.fold([])["steps"] == {}


def closed(batch: str, steps: list[int], fingerprint: str, grade: str = "normal") -> dict:
    return {"type": "batch_closed", "session": "tags", "batch": batch, "steps": steps, "base": "b", "head": "h",
            "plan_rev": "sha256:a", "fingerprint": fingerprint, "grade": grade, "triggers": []}


def verdict(batch: str, fingerprint: str, action: str, note: str = "") -> dict:
    return {"type": "verdict", "session": "tags", "batch": batch, "fingerprint": fingerprint, "action": action,
            "by": "e@x", "note": note, "t": "2026-10-30T09:00:00Z"}


def four_steps_two_batches() -> list[dict]:
    events = [{"type": "plan_revised", "session": "tags", "plan_rev": "sha256:a", "steps": [0, 1, 2, 3, 4, 5]}]
    for n in range(4):
        events += [{"type": "step_started", "session": "tags", "step": n},
                   {"type": "step_committed", "session": "tags", "step": n, "commit": f"c{n}"}]
        if n == 1:
            events.append(closed("B1", [0, 1], "sha256:f1"))
    events.append(closed("B2", [2, 3], "sha256:f2"))
    return events


def test_fold_matches_contract_example():
    """CONTRACT section 2: B1 verified, B2 waiting, one steer in the inbox."""
    events = four_steps_two_batches() + [
        verdict("B1", "sha256:f1", "verify"),
        {"type": "steer", "session": "tags", "t": "2026-10-30T09:01:00Z", "text": "use the query helper from #2"},
    ]
    assert ledger.fold(events) == {
        "session": "tags",
        "plan_rev": "sha256:a",
        "steps": {"0": "verified", "1": "verified", "2": "committed", "3": "committed", "4": "planned", "5": "planned"},
        "batches": [
            {"batch": "B1", "steps": [0, 1], "fingerprint": "sha256:f1", "grade": "normal", "state": "verified"},
            {"batch": "B2", "steps": [2, 3], "fingerprint": "sha256:f2", "grade": "normal", "state": "unverified"},
        ],
        "unverified": ["B2"],
        "inbox": [{"t": "2026-10-30T09:01:00Z", "kind": "steer", "text": "use the query helper from #2"}],
    }


def test_fold_two_closed_batches_are_unverified():
    """FR-5: the state the window reads when the coder must wait on B1."""
    assert ledger.fold(four_steps_two_batches())["unverified"] == ["B1", "B2"]


def test_fold_patch_reclose_and_stale_verdict():
    """FR-8, FR-11: patch keeps B1 unverified; a re-close replaces its fingerprint; the old one no longer counts."""
    events = four_steps_two_batches() + [verdict("B1", "sha256:f1", "patch"), closed("B1", [0, 1], "sha256:f1b")]
    state = ledger.fold(events)
    assert [b["batch"] for b in state["batches"]] == ["B1", "B2"]
    assert state["batches"][0]["fingerprint"] == "sha256:f1b"
    assert state["unverified"] == ["B1", "B2"]

    state = ledger.fold(events + [verdict("B1", "sha256:f1", "verify")])
    assert state["batches"][0]["state"] == "unverified"  # stale fingerprint ignored

    state = ledger.fold(events + [verdict("B1", "sha256:f1b", "verify")])
    assert state["batches"][0]["state"] == "verified"
    assert state["unverified"] == ["B2"]


def test_fold_reject_then_reset():
    """FR-10: reject puts the note in the inbox; reset sends the steps back and rejects later batches holding them."""
    events = four_steps_two_batches() + [verdict("B1", "sha256:f1", "reject", note="wrong model")]
    state = ledger.fold(events)
    assert state["batches"][0]["state"] == "rejected"
    assert state["unverified"] == ["B2"]
    assert state["inbox"] == [{"t": "2026-10-30T09:00:00Z", "kind": "reject", "batch": "B1", "text": "wrong model"}]

    events.append({"type": "reset", "session": "tags", "batch": "B1", "to": "base",
                   "rejected_ref": "refs/explain/rejected/tags/B1", "steps": [0, 1, 2, 3]})
    state = ledger.fold(events)
    assert state["steps"] == {str(n): "planned" for n in range(6)}
    assert [b["state"] for b in state["batches"]] == ["rejected", "rejected"]
    assert state["unverified"] == []


def test_fold_ignores_verdict_for_unknown_or_decided_batch():
    events = four_steps_two_batches() + [verdict("B9", "sha256:f9", "verify"), verdict("B1", "sha256:f1", "verify")]
    state = ledger.fold(events + [verdict("B1", "sha256:f1", "reject")])
    assert state["batches"][0]["state"] == "verified"
    assert state["inbox"] == []


def test_fold_filters_by_session():
    """Linked worktrees share one ledger; each session folds only its own events."""
    other = [{"type": "plan_revised", "session": "other", "plan_rev": "sha256:z", "steps": [0]},
             {"type": "batch_closed", "session": "other", "batch": "B1", "steps": [0], "fingerprint": "sha256:z1",
              "grade": "low"}]
    events = four_steps_two_batches() + other
    state = ledger.fold(events, session="tags")
    assert state["session"] == "tags" and state["plan_rev"] == "sha256:a"
    assert [b["fingerprint"] for b in state["batches"]] == ["sha256:f1", "sha256:f2"]
    assert ledger.fold(events, session="other")["steps"] == {"0": "planned"}
    assert ledger.fold([], session="tags")["session"] == "tags"
