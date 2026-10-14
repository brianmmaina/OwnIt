"""Append-only ledger: <git-common-dir>/explain/ledger.jsonl (NFR-2).

Location pattern from git-signoff's practice-session record (attest.py 1454-1536):
state in the git common dir is shared by every linked worktree.
"""

EVENT_TYPES = (
    "plan_revised", "step_started", "step_committed", "batch_closed",
    "checks_ran", "explained", "verdict", "steer", "reset",
)


def append(common_dir: str, event: dict) -> None:
    """Append one event under the lock file (works on macOS, Linux, Windows)."""
    raise NotImplementedError


def read(common_dir: str) -> list[dict]:
    raise NotImplementedError


def fold(events: list[dict]) -> dict:
    """Current state: steps, batches, verdicts, inbox."""
    raise NotImplementedError
