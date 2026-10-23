"""Git plumbing. Every git call goes through GitRepo; agents never run these steps.

Where this fits: GitRepo is S0 salvage and is used by every module that touches
git. git_common_dir (S1) locates the ledger. WORK_PREFIX names the session
branch the S2 CLI checks. promote and reset_to_verified are S6 (verify moves
explain/verified/<session>; reject resets explain/work/<session>).
"""

import os
import subprocess

from explain.errors import EXIT_GIT, ExplainError

NOTES_REF = "refs/notes/explain"
NOTES_TRACKING_REF = "refs/notes/explain-remote"
WORK_PREFIX = "explain/work/"
VERIFIED_PREFIX = "explain/verified/"
REJECTED_PREFIX = "refs/explain/rejected/"


# --- salvaged: jerrylin96/git-signoff skills/git-signoff/attest.py lines 223-252 @ c892880 ---
class GitRepo:
    """Thin subprocess wrapper; every command runs with cwd=self.path."""

    def __init__(self, path: str):
        self.path = path

    def git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        try:
            proc = subprocess.run(["git", *args], cwd=self.path, capture_output=True, text=True)
        except OSError as exc:
            raise ExplainError(EXIT_GIT, f"git {' '.join(args)} could not run: {exc}") from exc
        if check and proc.returncode != 0:
            raise ExplainError(EXIT_GIT, f"git {' '.join(args)} failed: {proc.stderr.strip()}")
        return proc

    def out(self, *args: str) -> str:
        return self.git(*args).stdout.strip()


def repo_root(cwd: str | None = None) -> str:
    """Repository root of the working directory (`git rev-parse --show-toplevel`)."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], cwd=cwd or os.getcwd(), capture_output=True, text=True
        )
    except OSError as exc:
        raise ExplainError(EXIT_GIT, f"git could not run: {exc}") from exc
    if proc.returncode != 0 or not proc.stdout.strip():
        raise ExplainError(EXIT_GIT, f"not inside a git repository: {proc.stderr.strip()}")
    return proc.stdout.strip()
# --- end salvaged skills/git-signoff/attest.py 223-252 ---


# --- salvaged: jerrylin96/git-signoff skills/git-signoff/attest.py lines 1740-1757 @ c892880 (notes now refs/notes/explain) ---
def _note_blob(repo: GitRepo, target: str) -> str | None:
    proc = repo.git("notes", f"--ref={NOTES_REF}", "list", target, check=False)
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None


def _restore_notes(repo: GitRepo, prior: dict[str, str | None]) -> list[str]:
    """Put each note back as it was before this run. Returns the steps that failed."""
    failures = []
    for target, blob in prior.items():
        if blob is None:
            proc = repo.git("notes", f"--ref={NOTES_REF}", "remove", "--ignore-missing", target, check=False)
            action = f"remove the note on {target[:7]}"
        else:
            proc = repo.git("notes", f"--ref={NOTES_REF}", "add", "-f", "-C", blob, target, check=False)
            action = f"restore the prior note on {target[:7]}"
        if proc.returncode != 0:
            failures.append(f"{action}: {proc.stderr.strip() or f'exit {proc.returncode}'}")
    return failures
# --- end salvaged skills/git-signoff/attest.py 1740-1757 ---


# --- salvaged: jerrylin96/git-signoff skills/git-signoff/attest.py lines 1760-1780 @ c892880 (rollback that never claims a state that is not true) ---
def _rollback_commit(repo: GitRepo) -> list[str]:
    """Drop the attestation commit just written (soft: its tree equals its parent's).
    Returns the failure, if any, so the caller never claims a removal that did not happen."""
    proc = repo.git("reset", "-q", "--soft", "HEAD~1", check=False)
    if proc.returncode != 0:
        return [f"remove the attestation commit (git reset --soft HEAD~1): {proc.stderr.strip() or f'exit {proc.returncode}'}"]
    return []


def _rollback_error(code: int, message: str, failures: list[str]) -> ExplainError:
    """The exit message must describe the repository as it *is*: when any
    rollback step failed, say so loudly instead of asserting a clean state."""
    if not failures:
        return ExplainError(code, message)
    return ExplainError(
        code,
        message
        + " ROLLBACK INCOMPLETE — the repository is NOT back in its pre-commit state: "
        + "; ".join(failures)
        + ". Inspect `git log -1` and `git notes --ref=signoff list` before doing anything else.",
    )
# --- end salvaged skills/git-signoff/attest.py 1760-1780 ---


# --- salvaged: jerrylin96/git-signoff skills/git-signoff/attest.py lines 1783-1799 @ c892880 (cat_sort_uniq notes merge + push) ---
def push_notes(repo: GitRepo, remote: str = "origin") -> tuple[bool, bool, str | None]:
    """(pushed, merged_remote, reason). Fetch origin's notes into the tracking
    ref (tolerating a remote with no notes yet), merge with cat_sort_uniq, push.
    Refusals are reported, never raised: the attestation commit stands."""
    fetch = repo.git("fetch", remote, f"+{NOTES_REF}:{NOTES_TRACKING_REF}", check=False)
    merged = False
    if fetch.returncode == 0:
        merge = repo.git("notes", f"--ref={NOTES_REF}", "merge", "-s", "cat_sort_uniq", NOTES_TRACKING_REF, check=False)
        if merge.returncode != 0:
            err = merge.stderr.strip().splitlines()
            return False, False, f"notes merge failed: {err[-1] if err else 'unknown error'}"
        merged = True
    push = repo.git("push", remote, NOTES_REF, check=False)
    if push.returncode != 0:
        err = push.stderr.strip().splitlines()
        return False, merged, f"notes push refused: {err[-1] if err else 'unknown error'}"
    return True, merged, None
# --- end salvaged skills/git-signoff/attest.py 1783-1799 ---


def git_common_dir(repo: GitRepo) -> str:
    """Absolute git common dir, shared by every linked worktree (ledger lives here)."""
    return os.path.abspath(os.path.join(repo.path, repo.out("rev-parse", "--git-common-dir")))


# --- new in Explain (sprint 6) -------------------------------------------
# Pattern to follow: the commit-tree + --force-with-lease push in
# git-signoff's _commit_target (attest.py lines 1802-1866 @ c892880).


def promote(repo: GitRepo, session: str, head: str) -> None:
    """Fast-forward explain/verified/<session> to head under a lease (FR-9)."""
    raise NotImplementedError


def reset_to_verified(repo: GitRepo, session: str, batch: str) -> str:
    """Reset explain/work/<session> to the last verified commit; keep the old tip
    under refs/explain/rejected/<batch>; return that ref (FR-10)."""
    raise NotImplementedError
