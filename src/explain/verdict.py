"""Verdicts bound to a fingerprint (FR-8 to FR-12).

Binding idea from git-signoff's approval marker (attest.py 1616-1657):
a decision only counts for the exact state it names.

The check here and the append run under separate holds of the ledger lock, so
a batch can close again (patch) or receive another verdict in between. That is
safe: ledger.fold() applies the same rule and ignores a verdict that no longer
names the batch's current fingerprint, or arrives after the batch was decided.

Where this fits: S2 (Brian). Only `explain verdict` calls record; there is no
MCP tool for it, so the coding agent cannot approve its own work. The S6
panel buttons run that same CLI command. What a verdict does to the state
(verified steps, reject note in the inbox) is applied in ledger.fold().
"""

from explain import gitops, ledger
from explain.errors import EXIT_STALE, EXIT_USAGE, ExplainError

ACTIONS = ("verify", "patch", "reject")


def reviewer(repo: gitops.GitRepo) -> str:
    """The engineer recording the verdict: `git config user.email`."""
    proc = repo.git("config", "user.email", check=False)
    email = proc.stdout.strip()
    if not email:
        raise ExplainError(EXIT_USAGE, "set git config user.email; a verdict records who made it")
    return email


def record(repo_root: str, session: str, batch: str, fingerprint: str, action: str, by: str = "",
           note: str = "") -> dict:
    """Append a verdict for `batch` and return the event.

    Refuses with EXIT_USAGE for an unknown action or batch, and with EXIT_STALE
    when `fingerprint` is not the batch's current one or the batch is already
    verified or rejected. `by` defaults to reviewer().
    """
    if action not in ACTIONS:
        raise ExplainError(EXIT_USAGE, f"unknown action {action!r}; use one of {', '.join(ACTIONS)}")
    repo = gitops.GitRepo(repo_root)
    common_dir = gitops.git_common_dir(repo)
    # the batch's current fingerprint is the one from its latest batch_closed, which fold keeps
    state = ledger.fold(ledger.read(common_dir), session=session)
    current = next((b for b in state["batches"] if b["batch"] == batch), None)
    if current is None:
        raise ExplainError(EXIT_USAGE, f"session {session!r} has no batch {batch}")
    if current["state"] != "unverified":
        raise ExplainError(EXIT_STALE, f"{batch} is already {current['state']}")
    if fingerprint != current["fingerprint"]:
        # the current fingerprint is not shown: the reviewer must look at the batch again
        raise ExplainError(EXIT_STALE, f"{batch} changed since {fingerprint} was reviewed; review it again")
    event = {
        "type": "verdict",
        "session": session,
        "batch": batch,
        "fingerprint": fingerprint,
        "action": action,
        "by": by or reviewer(repo),
        "note": note,
    }
    ledger.append(common_dir, event)
    return event
