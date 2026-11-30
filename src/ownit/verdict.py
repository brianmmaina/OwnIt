"""Verdicts on one commit, in order (FR-8 to FR-12; docs/FLOW.md card 7).

Binding idea from git-signoff's approval marker (attest.py 1616-1657):
a decision only counts for the exact state it names. Here that state is the
commit sha. Only the engineer records verdicts: the PreToolUse hook denies
`ownit verdict` from an agent.

B holds approved commits only, so approving is what moves B.

- approve: needs a passed pre-flight check for the commit (quiz.py) when the repo
  requires one (config require_quiz, default on); --force overrides. Resolves the scoping entry the commit names (OwnIt-Resolves), and
  any entry before it in a chain of fixes to fixes.
- patch: adds a patch entry to scoping.md; the commit stays in B..A.
- reject: adds a reject entry with its reason type and resets A to the commit's
  parent. Everything after it was unreviewed (reviews are in order), so nothing
  reviewed is lost. The dropped commits are kept for reference: a ref keeps each
  reachable, and rejected/index.json maps the entry to them. What the coder had
  not committed yet (it may already be on the next step) is kept the same way,
  as one commit, and the worktree is left clean: the redo starts from the
  rejected commit's parent and nothing else.

After any verdict B walks forward over each commit that is approved, or patched
with its entry resolved, and stops at the first that is neither.
"""

import json
import os

from ownit import commits, lock, quiz, scoping, state, testing
from ownit.errors import EXIT_STALE, EXIT_USAGE, OwnItError
from ownit.gitops import GitRepo

ACTIONS = ("approve", "patch", "reject")
# Why a commit was rejected, for the coder's redo and for the study (docs/FLOW.md card 8).
REJECT_REASONS = ("misread-plan", "approach", "bug", "scope", "quality", "other")


def reviewer(repo: GitRepo) -> str:
    """The engineer recording the verdict: `git config user.email`."""
    email = repo.git("config", "user.email", check=False).stdout.strip()
    if not email:
        raise OwnItError(EXIT_USAGE, "set git config user.email; a verdict records who made it")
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


def record(repo: GitRepo, feature: str, sha: str, action: str, by: str, note: str = "", reason: str | None = None,
           force: bool = False, require_quiz: bool = False) -> dict:
    """Apply one verdict and return {"commit", "action", "entry", "b"}. EXIT_STALE
    when sha is not the next commit to review; EXIT_USAGE for an unknown action
    or a patch / reject without a note."""
    if action not in ACTIONS:
        raise OwnItError(EXIT_USAGE, f"unknown action {action!r}; use one of {', '.join(ACTIONS)}")
    if action != "approve" and not note.strip():
        raise OwnItError(EXIT_USAGE, f"{action} needs --note: it is what the coder reads")
    if action == "reject" and reason not in REJECT_REASONS:
        raise OwnItError(EXIT_USAGE, f"reject needs --reason, one of {', '.join(REJECT_REASONS)}")
    sha = commits.full_sha(repo, sha)
    expected = next_to_review(repo, feature)
    if sha != expected:
        hint = f"next is {expected[:7]}" if expected else "nothing is awaiting review"
        raise OwnItError(EXIT_STALE, f"{sha[:7]} is not the next commit to review ({hint}); review in order")

    if action == "approve" and require_quiz and not force:
        taken = quiz.read(repo, feature, sha)
        if not taken or taken["result"] != "pass":
            raise OwnItError(EXIT_STALE, f"{sha[:7]} has no passed pre-flight check; run it from the panel, "
                                           "or approve with --force")
    shared = state.shared_dir(repo, feature)
    step = commits.trailers(repo, sha)["step"]
    entry = None
    if action == "approve":
        _resolve_chain(repo, feature, shared, sha)
    else:
        entry = scoping.add_entry(shared, action, note, by, step=step, sha=sha,
                                  reason=reason if action == "reject" else None)
    if action != "reject":
        commits.put_verdict(repo, feature, sha, action, by, entry)
    else:  # the reject entry in scoping.md is the record; the commit itself goes
        a = state.refs(repo, feature)["a"]
        dropped = repo.out("rev-list", "--reverse", f"{sha}~1..{a}").split()
        _keep_rejected(repo, feature, shared, entry, dropped)
        work = state.worktree(repo, feature)
        wip = _keep_uncommitted(repo, feature, work, entry)
        work.git("reset", "-q", "--hard", f"{sha}~1")
        # reset keeps untracked files, and `ownit commit` adds everything: without this the next step's new files
        # would land in the redo. No -x: ignored files (settings.local.json, node_modules) stay.
        work.git("clean", "-q", "-fd")
    result = {"commit": sha, "action": action, "entry": entry, "b": _advance(repo, feature, shared)}
    if action == "reject":
        result["wip"] = wip
    return result


def _keep_uncommitted(repo: GitRepo, feature: str, work: GitRepo, entry: str) -> str | None:
    """The coder's uncommitted work in A's worktree as a commit on top of A, kept by a ref next to the dropped
    commits; None when the worktree is clean. Made before the reject resets and cleans the worktree, so the
    engineer's reject never destroys work: `git show <sha>` (or cherry-pick) brings it back."""
    state.exclude_local_files(work)  # the coder's settings.local.json and build output are not its work
    head = work.out("rev-parse", "HEAD")
    tree = testing.worktree_tree(work)
    if tree == work.out("rev-parse", "HEAD^{tree}"):
        return None
    wip = work.out("commit-tree", tree, "-p", head, "-m", f"Uncommitted work in the coder's worktree when {entry} was rejected")
    repo.git("update-ref", state.rejected_ref(feature, wip), wip)
    return wip


def _keep_rejected(repo: GitRepo, feature: str, shared: str, entry: str, dropped: list[str]) -> None:
    """Keep the dropped commits reachable (a ref each) and note which entry dropped them, so the panel can still
    show what was rejected and compare the redo with it. Their review records go."""
    folder = os.path.join(shared, state.REJECTED_DIR)
    os.makedirs(folder, exist_ok=True)
    with lock.locked(shared):
        for gone in dropped:
            repo.git("update-ref", state.rejected_ref(feature, gone), gone)
            src = os.path.join(shared, state.COMMITS_DIR, f"{gone}.md")
            if os.path.exists(src):
                os.remove(src)
        index_path = os.path.join(folder, "index.json")
        index = lock.read_json(index_path) or {}
        index[entry] = dropped
        lock.write_atomic(index_path, json.dumps(index, indent=2))

