"""Verdicts on one commit, in order (FR-8 to FR-12; docs/FLOW.md card 7).

Binding idea from git-signoff's approval marker (attest.py 1616-1657):
a decision only counts for the exact state it names. Here that state is the
commit sha. Only the engineer records verdicts: the PreToolUse hook denies
`explain verdict` from an agent.

B holds approved commits only, so approving is what moves B.

- approve: resolves the scoping entry the commit names (Explain-Resolves), and
  any entry before it in a chain of fixes to fixes.
- patch: adds a patch entry to scoping.md; the commit stays in B..A.
- reject: adds a reject entry and resets A to the commit's parent. Everything
  after it was unreviewed (reviews are in order), so nothing reviewed is lost.

After any verdict B walks forward over each commit that is approved, or patched
with its entry resolved, and stops at the first that is neither.
"""

import os

from explain import commits, scoping, state
from explain.errors import EXIT_STALE, EXIT_USAGE, ExplainError
from explain.gitops import GitRepo

ACTIONS = ("approve", "patch", "reject")


def reviewer(repo: GitRepo) -> str:
    """The engineer recording the verdict: `git config user.email`."""
    email = repo.git("config", "user.email", check=False).stdout.strip()
    if not email:
        raise ExplainError(EXIT_USAGE, "set git config user.email; a verdict records who made it")
    return email


def next_to_review(repo: GitRepo, feature: str) -> str | None:
    """The oldest commit in B..A without a verdict."""
    for sha in state.pending(repo, feature):
        if commits.read(repo, feature, sha)["verdict"] is None:
            return sha
    return None


def _resolve_chain(repo: GitRepo, feature: str, shared: str, sha: str) -> None:
    """Approving a fix resolves the entry it names. If the commit that entry
    patched was itself a fix (it was patched again), its entry is done too."""
    open_ids = {e["id"] for e in scoping.open_entries(shared)}
    pending = state.pending(repo, feature)
    target = commits.trailers(repo, sha)["resolves"]
    while target in open_ids:
        scoping.resolve(shared, target, sha)
        open_ids.discard(target)
        patched = next((p for p in pending
                        if (commits.read(repo, feature, p)["verdict"] or {}).get("entry") == target), None)
        target = commits.trailers(repo, patched)["resolves"] if patched else None


def _advance(repo: GitRepo, feature: str, shared: str) -> str:
    """Walk B forward; return where it ends."""
    b = state.refs(repo, feature)["b"]
    new_b = b
    open_ids = {e["id"] for e in scoping.open_entries(shared)}
    for sha in state.pending(repo, feature):
        verdict = commits.read(repo, feature, sha)["verdict"]
        if verdict is None or verdict["action"] == "reject":
            break
        if verdict["action"] == "patch" and verdict["entry"] in open_ids:
            break
        new_b = sha
    if new_b != b:
        state.move_ref(repo, f"refs/heads/{state.branch_b(feature)}", new_b, b)
    return new_b


def record(repo: GitRepo, feature: str, sha: str, action: str, by: str, note: str = "") -> dict:
    """Apply one verdict and return {"commit", "action", "entry", "b"}. EXIT_STALE
    when sha is not the next commit to review; EXIT_USAGE for an unknown action
    or a patch / reject without a note."""
    if action not in ACTIONS:
        raise ExplainError(EXIT_USAGE, f"unknown action {action!r}; use one of {', '.join(ACTIONS)}")
    if action != "approve" and not note.strip():
        raise ExplainError(EXIT_USAGE, f"{action} needs --note: it is what the coder reads")
    sha = commits.full_sha(repo, sha)
    expected = next_to_review(repo, feature)
    if sha != expected:
        hint = f"next is {expected[:7]}" if expected else "nothing is awaiting review"
        raise ExplainError(EXIT_STALE, f"{sha[:7]} is not the next commit to review ({hint}); review in order")

    shared = state.shared_dir(repo, feature)
    step = commits.trailers(repo, sha)["step"]
    entry = None
    if action == "approve":
        _resolve_chain(repo, feature, shared, sha)
    else:
        entry = scoping.add_entry(shared, action, note, by, step=step, sha=sha)
    if action != "reject":
        commits.put_verdict(repo, feature, sha, action, by, entry)
    else:  # the reject entry in scoping.md is the record; the commit itself goes
        a = state.refs(repo, feature)["a"]
        dropped = repo.out("rev-list", f"{sha}~1..{a}").split()
        state.worktree(repo, feature).git("reset", "-q", "--hard", f"{sha}~1")
        for gone in dropped:
            try:
                os.remove(os.path.join(shared, state.COMMITS_DIR, f"{gone}.md"))
            except FileNotFoundError:
                pass
    return {"commit": sha, "action": action, "entry": entry, "b": _advance(repo, feature, shared)}
