"""scoping.md: the coder's only input (docs/FLOW.md "scoping.md").

The core is the only writer, under lock.locked(): `explain seed` writes the
plan, and `explain verdict` / `explain steer` add entries. Agents only read it.

Entries have ids S1, S2, ... A commit that addresses one names it in a trailer:

    Explain-Step: #3
    Explain-Resolves: S3

When that commit is approved the entry moves from Open to Resolved. The coder
handles every open patch and reject before its next plan step; a steer applies
from then on and needs no commit of its own.
"""

KINDS = ("patch", "reject", "steer")
STEP_TRAILER = "Explain-Step"
RESOLVES_TRAILER = "Explain-Resolves"


def seed(shared: str, title: str, plan_text: str) -> str:
    """Write a fresh scoping.md holding the approved plan verbatim, with empty
    Open and Resolved sections. Refuses (EXIT_USAGE) when one exists. Returns its path."""
    raise NotImplementedError


def add_entry(shared: str, kind: str, note: str, by: str, step: int | None = None, sha: str | None = None) -> str:
    """Append an entry to Open and return its id. patch and reject name the
    step and commit; steer names neither."""
    raise NotImplementedError


def resolve(shared: str, entry_id: str, sha: str) -> None:
    """Move an entry from Open to Resolved, naming the approved commit that resolved it."""
    raise NotImplementedError


def open_entries(shared: str) -> list[dict]:
    """The Open entries in order: {"id", "kind", "step", "sha", "by", "note"}."""
    raise NotImplementedError


def content_hash(shared: str) -> str:
    """sha256 of scoping.md, compared with `seen` by the PreToolUse hook."""
    raise NotImplementedError
