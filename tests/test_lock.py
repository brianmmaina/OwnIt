"""The shared-dir lock (NFR-4). Moved here from the ledger tests."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from explain import lock
from explain.errors import EXIT_STALE, ExplainError

SRC = str(Path(__file__).resolve().parents[1] / "src")


def spawn(code: str, *args: str) -> subprocess.Popen:
    env = {**os.environ, "PYTHONPATH": SRC}
    return subprocess.Popen([sys.executable, "-c", code, *args], env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)


def test_lock_is_released(tmp_path):
    with lock.locked(str(tmp_path)):
        assert os.path.exists(lock.lock_path(str(tmp_path)))
    assert not os.path.exists(lock.lock_path(str(tmp_path)))


def test_busy_lock_times_out_with_exit_3(tmp_path, monkeypatch):
    """A live lock is respected; the writer gives up with exit 3, not a hang."""
    monkeypatch.setattr(lock, "LOCK_TIMEOUT", 0.2)
    held = lock.lock_path(str(tmp_path))
    Path(held).write_text(json.dumps({"pid": os.getpid(), "host": "elsewhere"}))
    with pytest.raises(ExplainError) as info:
        with lock.locked(str(tmp_path)):
            pass
    assert info.value.code == EXIT_STALE
    assert os.path.exists(held)  # someone else's lock is never removed


def test_old_lock_is_cleared(tmp_path):
    """A lock older than STALE_AFTER was left by a crashed writer (the Windows path)."""
    held = lock.lock_path(str(tmp_path))
    Path(held).write_text("{}")
    old = time.time() - lock.STALE_AFTER - 5
    os.utime(held, (old, old))
    with lock.locked(str(tmp_path)):
        pass


@pytest.mark.skipif(os.name == "nt", reason="dead-pid detection is POSIX only; Windows clears by age")
def test_lock_of_a_dead_writer_is_cleared_at_once(tmp_path):
    proc = spawn("pass")
    proc.wait()
    held = lock.lock_path(str(tmp_path))
    Path(held).write_text(json.dumps({"pid": proc.pid, "host": socket.gethostname()}))
    with lock.locked(str(tmp_path)):
        pass


def test_concurrent_writers_never_interleave(tmp_path):
    """Four processes appending under the lock give 4 x 50 whole lines."""
    code = (
        "import os, sys\nfrom explain import lock\n"
        "for i in range(50):\n"
        "    with lock.locked(sys.argv[1]):\n"
        "        with open(os.path.join(sys.argv[1], 'out.txt'), 'a', encoding='utf-8') as fh:\n"
        "            fh.write(sys.argv[2] + str(i) + '\\n')\n"
    )
    procs = [spawn(code, str(tmp_path), f"w{n}-") for n in range(4)]
    for proc in procs:
        _, err = proc.communicate(timeout=120)
        assert proc.returncode == 0, err.decode()
    lines = (tmp_path / "out.txt").read_text(encoding="utf-8").splitlines()
    assert sorted(lines) == sorted(f"w{n}-{i}" for n in range(4) for i in range(50))
