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

import json
import os
import re
import shutil

from explain import lock
from explain.config import integration_branch
from explain.errors import EXIT_STALE, EXIT_USAGE, ExplainError
from explain.gitops import GitRepo, git_common_dir

FEATURE_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")

PLAN_FILE = "plan.md"
COMMITS_DIR = "commits"
SEEN_FILE = "seen"
TARGET_FILE = "target"  # "<target branch> <base sha>", fixed at start
WORKTREE_DIR = "work"
CODER_FILE = "coder.json"  # written by the hook while the coder waits on the engineer (a permission prompt)
LAST_TOOL_FILE = "coder-last.json"  # the coder's latest tool call, so the panel can say what it is asking for
CODER_IDLE_FILE = "coder-idle"  # the coder's Claude Code ended its turn; the panel restarts it when there is work
REJECTED_DIR = "rejected"  # rejected/index.json: reject entry -> the commits it dropped
LOCAL_SETTINGS = ".claude/settings.local.json"  # per-feature allow rules, in A's worktree (git path: always "/")
INTERVIEW_FILE = "interview.md"  # the explainer's signoff summary, read by attest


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


def refs(repo: GitRepo, feature: str) -> dict:
    """{"b": sha, "a": sha}; EXIT_USAGE when the feature was never started."""
    names = {"b": f"refs/heads/{branch_b(feature)}", "a": f"refs/heads/{branch_a(feature)}"}
    # One git call for both branches (for-each-ref takes exact names; a missing one is just absent).
    found = dict(line.split(" ", 1)[::-1] for line in
                 repo.out("for-each-ref", "--format=%(objectname) %(refname)", *names.values()).splitlines())
    out = {}
    for key, ref in names.items():
        if ref not in found:
            raise ExplainError(EXIT_USAGE, f"no feature {feature!r} ({ref} is missing); run explain start {feature}")
        out[key] = found[ref]
    return out


def move_ref(repo: GitRepo, ref: str, new: str, old: str) -> None:
    """Point `ref` at `new` only if it still points at `old` (compare and swap).

    Two writers moving the same ref cannot overwrite each other: the second
    one fails with EXIT_STALE and must re-read the refs.
    """
    proc = repo.git("update-ref", ref, new, old, check=False)
    if proc.returncode != 0:
        raise ExplainError(EXIT_STALE, f"{ref} moved since it was read; re-read and retry")


def feature_from(repo: GitRepo, feature: str | None) -> str:
    """The feature named on the command line, else the one whose B or A is
    checked out here (the coder runs in A's worktree)."""
    if feature:
        return check_feature(feature)
    branch = repo.git("rev-parse", "--abbrev-ref", "HEAD", check=False).stdout.strip()
    for prefix in ("explain/", "explain-work/"):
        if branch.startswith(prefix):
            return check_feature(branch[len(prefix):])
    raise ExplainError(EXIT_USAGE, f"on branch {branch!r}, which is not an explain branch; pass --feature")


def target(repo: GitRepo, feature: str) -> tuple[str, str]:
    """(target branch, base): where the PR goes, and the tip the feature started
    from. base..A are the feature's commits, however far the target moves on."""
    with open(os.path.join(shared_dir(repo, feature), TARGET_FILE), encoding="utf-8") as fh:
        name, base = fh.read().split()
    return name, base


def pending(repo: GitRepo, feature: str) -> list[str]:
    """B..A oldest first: the commits awaiting review."""
    r = refs(repo, feature)
    out = repo.out("rev-list", "--reverse", f"{r['b']}..{r['a']}")
    return out.split() if out else []


def worktree(repo: GitRepo, feature: str) -> GitRepo:
    """A's worktree, where the coder works and the core commits for it."""
    return GitRepo(os.path.join(shared_dir(repo, feature), WORKTREE_DIR))


def start(repo: GitRepo, feature: str, config: dict) -> dict:
    """`explain start <feature>`: resolve the target branch, create B and A at
    its tip, add the A worktree under the shared dir, and create
    the shared dir. Refuses (EXIT_USAGE) when the feature already exists.
    Returns the refs and paths for the CLI to print."""
    shared = shared_dir(repo, feature)
    name, _source = integration_branch(repo, config)
    if name is None:
        raise ExplainError(EXIT_USAGE, "no target branch: set integration_branch in .explain/config.json")
    tip = None
    for ref in (f"refs/heads/{name}", f"refs/remotes/origin/{name}"):
        proc = repo.git("rev-parse", "--verify", "-q", f"{ref}^{{commit}}", check=False)
        if proc.returncode == 0:
            tip = proc.stdout.strip()
            break
    if tip is None:
        raise ExplainError(EXIT_USAGE, f"target branch {name!r} does not exist here or on origin")
    for branch in (branch_b(feature), branch_a(feature)):
        if repo.git("rev-parse", "--verify", "-q", f"refs/heads/{branch}", check=False).returncode == 0:
            raise ExplainError(EXIT_USAGE, f"feature {feature!r} already exists ({branch})")
    if os.path.exists(shared):
        raise ExplainError(EXIT_USAGE, f"feature {feature!r} already has a shared dir at {shared}")
    # The coder's worktree is checked out from the target, so it only gets the hooks, skills and allow list that
    # are committed. Uncommitted ones would silently be missing there.
    if repo.out("status", "--porcelain", "--", ".claude"):
        raise ExplainError(EXIT_USAGE, "Explain's setup in .claude/ has uncommitted changes; commit them first "
                                       "(explain init --commit) so the coder gets them")

    os.makedirs(os.path.join(shared, COMMITS_DIR))
    with open(os.path.join(shared, TARGET_FILE), "w", encoding="utf-8") as fh:
        fh.write(f"{name} {tip}\n")
    repo.git("branch", branch_b(feature), tip)
    work = os.path.join(shared, WORKTREE_DIR)
    repo.git("worktree", "add", "-q", "-b", branch_a(feature), work, tip)
    return {"feature": feature, "target": name, "refs": {"b": tip, "a": tip}, "shared": shared, "worktree": work}


def rejected_ref(feature: str, sha: str = "") -> str:
    """Keeps a rejected commit reachable (not garbage-collected) so its diff can still be shown."""
    return f"refs/explain/rejected/{check_feature(feature)}" + (f"/{sha}" if sha else "")


def coder_idle(repo: GitRepo, feature: str) -> bool:
    return os.path.exists(os.path.join(shared_dir(repo, feature), CODER_IDLE_FILE))


def coder_waiting(repo: GitRepo, feature: str) -> dict | None:
    """{"message", "t", "tool", "command"} while the coder's Claude Code waits on the engineer, else None."""
    return lock.read_json(os.path.join(shared_dir(repo, feature), CODER_FILE))


def discard(repo: GitRepo, feature: str) -> dict:
    """`explain discard <f>`: remove B, A, A's worktree and the shared dir. Commits already pushed or attested
    elsewhere stay where they are; this only cleans up this clone."""
    shared = shared_dir(repo, feature)
    removed = []
    work = os.path.join(shared, WORKTREE_DIR)
    if os.path.exists(work):
        repo.git("worktree", "remove", "--force", work, check=False)
        removed.append(work)
    repo.git("worktree", "prune", check=False)
    for branch in (branch_a(feature), branch_b(feature)):
        if repo.git("branch", "-D", branch, check=False).returncode == 0:
            removed.append(branch)
    for ref in repo.out("for-each-ref", "--format=%(refname)", f"{rejected_ref(feature)}/").split():
        repo.git("update-ref", "-d", ref, check=False)
    if os.path.exists(shared):
        shutil.rmtree(shared)
        removed.append(shared)
    if not removed:
        raise ExplainError(EXIT_USAGE, f"no feature {feature!r} to discard")
    return {"feature": feature, "removed": removed}


BUILD_OUTPUT = ("__pycache__/", "*.pyc", ".DS_Store", "node_modules/")  # never the coder's work, even without a .gitignore


def exclude_local_files(repo: GitRepo) -> None:
    """List LOCAL_SETTINGS and common build output in the repository's own exclude file (info/exclude, shared by
    every worktree, never committed), so Claude Code's per-machine permission choices and stray build files never
    land in a commit. Files already tracked are unaffected."""
    exclude = os.path.join(git_common_dir(repo), "info", "exclude")
    os.makedirs(os.path.dirname(exclude), exist_ok=True)
    lines = open(exclude, encoding="utf-8").read().splitlines() if os.path.exists(exclude) else []
    missing = [p for p in ("/" + LOCAL_SETTINGS, *BUILD_OUTPUT) if p not in lines]
    if missing:
        with open(exclude, "a", encoding="utf-8") as fh:
            fh.write(("\n" if lines and lines[-1] else "") + "\n".join(missing) + "\n")


def allow(repo: GitRepo, feature: str, rule: str) -> dict:
    """`explain allow <rule>`: let this feature's coder run `rule` (e.g. `Bash(pytest:*)`) without asking.
    Written to settings.local.json in A's worktree, which git ignores for every worktree (info/exclude), so the
    rule never lands in a commit."""
    if not re.fullmatch(r"[A-Za-z]+(\([^()]+\))?", rule):
        raise ExplainError(EXIT_USAGE, f"not a permission rule: {rule!r} (expected e.g. Bash(pytest:*))")
    exclude_local_files(repo)
    path = os.path.join(shared_dir(repo, feature), WORKTREE_DIR, *LOCAL_SETTINGS.split("/"))
    try:
        with open(path, encoding="utf-8") as fh:
            settings = json.load(fh)
    except FileNotFoundError:
        settings = {}
    except ValueError as exc:
        raise ExplainError(EXIT_USAGE, f"{path} is not valid JSON ({exc})") from None
    rules = settings.setdefault("permissions", {}).setdefault("allow", [])
    if rule not in rules:
        rules.append(rule)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(settings, fh, indent=2)
        fh.write("\n")
    return {"rule": rule, "settings": path}
