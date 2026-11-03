"""Per-feature state: two branches and a shared dir (docs/FLOW.md "State").

Replaces the ledger. For a feature `tags`:

    B   refs/heads/explain/tags         approved commits only; becomes the PR
    A   refs/heads/explain-work/tags    commits the coder has written

B is an ancestor of A, and B..A are the commits awaiting review. A cannot be
explain/tags/work: git stores refs as paths, so a branch explain/tags blocks
any explain/tags/<x>.

The shared dir is <git-common-dir>/explain/<feature>/, so every linked worktree
sees the same files. Only the core writes there, under lock.locked().
"""

import os
import re

from explain.errors import EXIT_STALE, EXIT_USAGE, ExplainError
from explain.gitops import GitRepo, git_common_dir

FEATURE_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")

PLAN_FILE = "plan.md"
SCOPING_FILE = "scoping.md"
COMMITS_DIR = "commits"
SEEN_FILE = "seen"
WORKTREE_DIR = "work"


def check_feature(feature: str) -> str:
    """The feature name, or EXIT_USAGE. Lower case, no slashes: it is part of
    three ref names and a directory name."""
    if not FEATURE_RE.match(feature):
        raise ExplainError(EXIT_USAGE, f"feature name {feature!r}: use lower-case letters, digits, '.', '_', '-'")
    return feature


def branch_b(feature: str) -> str:
    return f"explain/{check_feature(feature)}"


def branch_a(feature: str) -> str:
    return f"explain-work/{check_feature(feature)}"


def shared_dir(repo: GitRepo, feature: str) -> str:
    return os.path.join(git_common_dir(repo), "explain", check_feature(feature))


def commit_file(repo: GitRepo, feature: str, sha: str) -> str:
    """commits/<sha>.md: the explanation and verdict for one commit."""
    return os.path.join(shared_dir(repo, feature), COMMITS_DIR, f"{sha}.md")


def refs(repo: GitRepo, feature: str) -> dict:
    """{"b": sha, "a": sha}; EXIT_USAGE when the feature was never started."""
    names = {"b": f"refs/heads/{branch_b(feature)}", "a": f"refs/heads/{branch_a(feature)}"}
    out = {}
    for key, ref in names.items():
        proc = repo.git("rev-parse", "--verify", "-q", ref, check=False)
        if proc.returncode != 0:
            raise ExplainError(EXIT_USAGE, f"no feature {feature!r} ({ref} is missing); run explain start {feature}")
        out[key] = proc.stdout.strip()
    return out


def move_ref(repo: GitRepo, ref: str, new: str, old: str) -> None:
    """Point `ref` at `new` only if it still points at `old` (compare and swap).

    Two writers moving the same ref cannot overwrite each other: the second
    one fails with EXIT_STALE and must re-read the refs.
    """
    proc = repo.git("update-ref", ref, new, old, check=False)
    if proc.returncode != 0:
        raise ExplainError(EXIT_STALE, f"{ref} moved since it was read; re-read and retry")


def start(repo: GitRepo, feature: str, config: dict) -> dict:
    """`explain start <feature>`: resolve the target branch, create B and A at
    its tip, add the A worktree under the shared dir, and create
    the shared dir. Refuses (EXIT_USAGE) when the feature already exists.
    Returns the refs and paths for the CLI to print."""
    raise NotImplementedError
