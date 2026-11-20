"""Git plumbing. Every git call goes through GitRepo; agents never run these steps."""

import os
import subprocess

from explain.errors import EXIT_GIT, ExplainError

NOTES_REF = "refs/notes/explain"
NOTES_TRACKING_REF = "refs/notes/explain-remote"
# Branch and ref names per feature live in state.py.


# --- salvaged: jerrylin96/git-signoff skills/git-signoff/attest.py lines 223-252 @ c892880 ---
class GitRepo:
    """Thin subprocess wrapper; every command runs with cwd=self.path."""

    def __init__(self, path: str):
        self.path = path

    def git(self, *args: str, check: bool = True, env: dict | None = None) -> subprocess.CompletedProcess:
        try:
            proc = subprocess.run(["git", *args], cwd=self.path, capture_output=True, text=True,
                                  env={**os.environ, **env} if env else None)
        except OSError as exc:
            raise ExplainError(EXIT_GIT, f"git {' '.join(args)} could not run: {exc}") from exc
        if check and proc.returncode != 0:
            raise ExplainError(EXIT_GIT, f"git {' '.join(args)} failed: {proc.stderr.strip()}")
        return proc

    def out(self, *args: str) -> str:
        return self.git(*args).stdout.strip()


_ROOTS: dict[str, str] = {}
_COMMON_DIRS: dict[str, str] = {}
# Both answers depend only on the folder, so each process asks git once per folder. On Windows every git process
# costs about 0.1 s, and these two lookups were a third of all git calls (`explain next --wait` repeats them).


def repo_root(cwd: str | None = None) -> str:
    """Repository root of the working directory (`git rev-parse --show-toplevel`)."""
    key = os.path.realpath(cwd or os.getcwd())
    if key not in _ROOTS:
        _ROOTS[key] = _repo_root(key)
    return _ROOTS[key]


def _repo_root(cwd: str) -> str:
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


# --- salvaged: jerrylin96/git-signoff skills/git-signoff/attest.py lines 1783-1799 @ c892880 (cat_sort_uniq notes merge + push) ---
def push_notes(repo: GitRepo, remote: str = "origin", ref: str = NOTES_REF,
               tracking: str = NOTES_TRACKING_REF) -> tuple[bool, bool, str | None]:
    """(pushed, merged_remote, reason). Fetch origin's notes into the tracking
    ref (tolerating a remote with no notes yet), merge with cat_sort_uniq, push.
    Refusals are reported, never raised: the attestation commit stands."""
    fetch = repo.git("fetch", remote, f"+{ref}:{tracking}", check=False)
    merged = False
    if fetch.returncode == 0:
        merge = repo.git("notes", f"--ref={ref}", "merge", "-s", "cat_sort_uniq", tracking, check=False)
        if merge.returncode != 0:
            err = merge.stderr.strip().splitlines()
            return False, False, f"notes merge failed: {err[-1] if err else 'unknown error'}"
        merged = True
    push = repo.git("push", remote, ref, check=False)
    if push.returncode != 0:
        err = push.stderr.strip().splitlines()
        return False, merged, f"notes push refused: {err[-1] if err else 'unknown error'}"
    return True, merged, None
# --- end salvaged skills/git-signoff/attest.py 1783-1799 ---


def git_common_dir(repo: GitRepo) -> str:
    """Absolute git common dir, shared by every linked worktree (the shared dir lives here)."""
    key = os.path.realpath(repo.path)
    if key not in _COMMON_DIRS:
        _COMMON_DIRS[key] = os.path.abspath(os.path.join(repo.path, repo.out("rev-parse", "--git-common-dir")))
    return _COMMON_DIRS[key]
