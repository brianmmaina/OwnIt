"""The coder's two commands: `explain next` and `explain commit` (docs/FLOW.md card 4).

next answers, in this order:
  fix      an open patch or reject that no commit in B..A addresses yet
  waiting  B..A already holds N commits (it polls up to `wait` seconds first)
  go       the lowest plan step with no commit on A yet
  done     nothing left

commit makes the commit itself, in A's worktree, with the trailers. A plan step
is refused while the window is full; a fix or redo (`resolves`) never is, or the
coder and B would wait on each other.
"""

import os
import time
from pathlib import Path

from explain import commits, plan, scoping, state, window
from explain.errors import EXIT_STALE, EXIT_USAGE, ExplainError
from explain.gitops import GitRepo

POLL = 1.0


def _mark_seen(shared: str) -> None:
    """The coder has now read scoping.md as it is; the hook stays quiet until it changes."""
    with open(os.path.join(shared, state.SEEN_FILE), "w", encoding="utf-8") as fh:
        fh.write(scoping.content_hash(shared) + "\n")


def _plan_steps(shared: str) -> list:
    return plan.parse(scoping.read(shared)["plan"])


def _step_json(step) -> dict:
    return {"number": step.number, "title": step.title, "intent": step.intent, "touches": step.touches,
            "acceptance": step.acceptance, "depends_on": step.depends_on, "risk": step.risk}


def _fix(repo: GitRepo, feature: str, entries: list[dict]) -> dict | None:
    addressed = {commits.trailers(repo, sha)["resolves"] for sha in state.pending(repo, feature)}
    for entry in entries:
        if entry["kind"] in ("patch", "reject") and entry["id"] not in addressed:
            return entry
    return None


def next_action(repo: GitRepo, feature: str, config: dict, wait: float = 60.0) -> dict:
    shared = state.shared_dir(repo, feature)
    deadline = time.monotonic() + wait
    while True:
        entries = scoping.open_entries(shared)
        steers = [e for e in entries if e["kind"] == "steer"]
        fix = _fix(repo, feature, entries)
        if fix:
            _mark_seen(shared)
            return {"action": "fix", "entry": fix, "steers": steers}
        unreviewed = len(state.pending(repo, feature))
        if window.may_start_next(unreviewed, config):
            break
        if time.monotonic() >= deadline:
            return {"action": "waiting", "reason": f"{unreviewed} unreviewed commits (max {config['max_unverified']})"}
        time.sleep(POLL)

    a = state.refs(repo, feature)["a"]
    log = repo.out("rev-list", f"{state.target(repo, feature)[1]}..{a}")
    done = {commits.trailers(repo, sha)["step"] for sha in log.split()}
    _mark_seen(shared)
    for step in _plan_steps(shared):
        if step.number not in done:
            return {"action": "go", "step": _step_json(step), "steers": steers}
    return {"action": "done"}


def commit(repo: GitRepo, feature: str, config: dict, step: int, message: str, resolves: str | None = None) -> dict:
    shared = state.shared_dir(repo, feature)
    if step not in {s.number for s in _plan_steps(shared)}:
        raise ExplainError(EXIT_USAGE, f"the plan has no step #{step}")
    if not message.strip():
        raise ExplainError(EXIT_USAGE, "the commit message is empty")
    if resolves:
        entry = next((e for e in scoping.open_entries(shared) if e["id"] == resolves), None)
        if entry is None or entry["kind"] == "steer":
            raise ExplainError(EXIT_USAGE, f"{resolves} is not an open patch or reject")
    elif not window.may_start_next(len(state.pending(repo, feature)), config):
        raise ExplainError(EXIT_STALE, "the window is full; run explain next and wait for review")

    work = state.worktree(repo, feature)
    branch = work.out("rev-parse", "--abbrev-ref", "HEAD")
    if branch != state.branch_a(feature):
        raise ExplainError(EXIT_USAGE, f"{work.path} is on {branch!r}, not {state.branch_a(feature)}")
    _exclude_local_settings(work)
    if not work.out("status", "--porcelain"):
        raise ExplainError(EXIT_USAGE, "nothing to commit in the worktree")
    trailer_block = f"Explain-Step: #{step}" + (f"\nExplain-Resolves: {resolves}" if resolves else "")
    work.git("add", "-A")
    work.git("commit", "-q", "-m", message.strip(), "-m", trailer_block)
    return {"step": step, "commit": work.out("rev-parse", "HEAD"), "resolves": resolves}


# Claude Code writes the coder's own permission choices here; they belong to the machine, never to a commit.
LOCAL_ONLY = (".claude/settings.local.json",)


def _exclude_local_settings(work) -> None:
    """Keep Claude Code's local settings out of the coder's commits: list them in the repository's own exclude file
    (info/exclude, shared by every worktree, never committed)."""
    exclude = Path(work.out("rev-parse", "--git-common-dir"))
    if not exclude.is_absolute():
        exclude = Path(work.path) / exclude
    exclude = exclude / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    lines = exclude.read_text(encoding="utf-8").splitlines() if exclude.exists() else []
    missing = [p for p in LOCAL_ONLY if p not in lines]
    if missing:
        with exclude.open("a", encoding="utf-8") as f:
            if lines and lines[-1] != "":
                f.write("\n")
            f.write("\n".join(missing) + "\n")
