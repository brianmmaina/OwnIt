"""Verdicts bound to a fingerprint (FR-8 to FR-12).

Binding idea from git-signoff's approval marker (attest.py 1616-1657):
a decision only counts for the exact state it names.
"""

ACTIONS = ("verify", "patch", "reject")


def record(repo_root: str, batch: str, fingerprint: str, action: str, by: str, note: str = "") -> None:
    """Refuse with EXIT_STALE when fingerprint is not the batch's current one."""
    raise NotImplementedError
