"""One file per commit awaiting or past review: commits/<sha>.md in the shared dir.

    # Commit 3b248a5 (step #1)

    ## Explanation

    <written by the explain agent through `ownit explanation`>

    ## Verdict

    patch by bmmaina@bu.edu 2026-11-03T10:24:00Z -> S1

The verdict line is the only machine-read part: `<action> by <email> <utc>[ -> S<n>]`.
The commit's own trailers (OwnIt-Step, OwnIt-Resolves) are read from git.
"""

import os
import re

from ownit import interview, lock, plan, scoping, state
from ownit.errors import EXIT_USAGE, OwnItError, utc_now
from ownit.gitops import GitRepo

NO_EXPLANATION = "_not explained yet_"
NO_VERDICT = "_awaiting review_"
_VERDICT = re.compile(r"^(?P<action>approve|patch|reject) by (?P<by>\S+) (?P<t>\S+)(?: -> (?P<entry>S\d+))?$")


def full_sha(repo: GitRepo, sha: str) -> str:
    proc = repo.git("rev-parse", "--verify", "-q", f"{sha}^{{commit}}", check=False)
    if proc.returncode != 0:
        raise OwnItError(EXIT_USAGE, f"no commit {sha!r}")
    return proc.stdout.strip()


def trailers(repo: GitRepo, sha: str) -> dict:
    """{"step": int | None, "resolves": "S<n>" | None} from the commit message."""
    out = repo.out("log", "-1", "--format=%(trailers:only,unfold)", sha)
    found = dict(line.split(": ", 1) for line in out.splitlines() if ": " in line)
    step = found.get("OwnIt-Step", "").lstrip("#")
    return {"step": int(step) if step.isdigit() else None, "resolves": found.get("OwnIt-Resolves") or None}


def _path(repo: GitRepo, feature: str, sha: str) -> str:
    return os.path.join(state.shared_dir(repo, feature), state.COMMITS_DIR, f"{sha}.md")


def read(repo: GitRepo, feature: str, sha: str) -> dict:
    """{"explanation": str | None, "verdict": {"action", "by", "t", "entry"} | None}."""
    try:
        with open(_path(repo, feature, sha), encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        return {"explanation": None, "verdict": None}
    _, _, rest = text.partition("\n## Explanation\n")
    # The last one: the explanation is the explainer's markdown and may have a "## Verdict" heading of its own.
    explanation, found, verdict_part = rest.rpartition("\n## Verdict\n")
    if not found:
        explanation, verdict_part = rest, ""
    explanation = explanation.strip()
    match = _VERDICT.match(verdict_part.strip())
    return {
        "explanation": None if explanation == NO_EXPLANATION else explanation,
        "verdict": match.groupdict() if match else None,
    }


def _write(repo: GitRepo, feature: str, sha: str, explanation: str | None, verdict: dict | None) -> None:
    step = trailers(repo, sha)["step"]
    line = NO_VERDICT
    if verdict:
        line = f"{verdict['action']} by {verdict['by']} {verdict['t']}"
        if verdict.get("entry"):
            line += f" -> {verdict['entry']}"
    text = (f"# Commit {sha[:7]} (step #{step})\n\n## Explanation\n\n{explanation or NO_EXPLANATION}\n\n"
            f"## Verdict\n\n{line}\n")
    lock.write_atomic(_path(repo, feature, sha), text)


def put_explanation(repo: GitRepo, feature: str, sha: str, text: str) -> None:
    """Write (or rewrite) the explanation; only for a commit awaiting review."""
    sha = full_sha(repo, sha)
    if sha not in state.pending(repo, feature):
        raise OwnItError(EXIT_USAGE, f"{sha[:7]} is not awaiting review in feature {feature!r}")
    if not text.strip():
        raise OwnItError(EXIT_USAGE, "the explanation is empty")
    with lock.locked(state.shared_dir(repo, feature)):
        _write(repo, feature, sha, text.strip(), read(repo, feature, sha)["verdict"])


def put_verdict(repo: GitRepo, feature: str, sha: str, action: str, by: str, entry: str | None) -> dict:
    """Record a verdict. verdict.record checks the rules first."""
    verdict = {"action": action, "by": by, "t": utc_now(), "entry": entry}
    with lock.locked(state.shared_dir(repo, feature)):
        _write(repo, feature, sha, read(repo, feature, sha)["explanation"], verdict)
    return verdict


def _row(repo: GitRepo, feature: str, sha: str) -> dict:
    record = read(repo, feature, sha)
    return {"commit": sha, **trailers(repo, sha), "subject": repo.out("log", "-1", "--format=%s", sha),
            "explained": record["explanation"] is not None,
            "verdict": record["verdict"]["action"] if record["verdict"] else None,
            "quiz": _quiz_result(repo, feature, sha), "tests_run": _tests_result(repo, feature, sha)}


def _tests_result(repo: GitRepo, feature: str, sha: str) -> bool | None:
    """True / False when `ownit test` ran at this commit, None when it did not (or could not run)."""
    from ownit import testing  # testing imports commits

    run = testing.read(repo, feature, sha)
    return None if run is None or not run.get("ran", True) else bool(run["passed"])


def _quiz_result(repo: GitRepo, feature: str, sha: str) -> str | None:
    from ownit import quiz  # quiz imports this module

    record = quiz.read(repo, feature, sha)
    return record["result"] if record else None


def unreviewed(repo: GitRepo, feature: str) -> list[str]:
    """B..A commits with no verdict yet: what counts against the coder's lead (window.py)."""
    return [sha for sha in state.pending(repo, feature) if read(repo, feature, sha)["verdict"] is None]


def dropped_by(repo: GitRepo, feature: str) -> dict:
    """{reject entry id: [shas it dropped, oldest first]}, from rejected/index.json (verdict._keep_rejected)."""
    return lock.read_json(os.path.join(state.shared_dir(repo, feature), state.REJECTED_DIR, "index.json")) or {}


def _subject(repo: GitRepo, sha: str) -> str:
    return repo.git("log", "-1", "--format=%s", sha, check=False).stdout.strip()


def open_reject(entries: list[dict]) -> dict | None:
    """The open reject, if any: no new step until its redo is approved (window.py)."""
    return next((e for e in entries if e["kind"] == "reject"), None)


def _progress(doc: dict, history: list[dict], unreviewed_count: int, max_unverified: int) -> dict:
    """Where the feature stands, for the panel. working_on is the coder's next job as `ownit next` would
    answer it: {"kind": "fix", "entry"}, {"kind": "paused", "entry"} (a redo awaits review),
    {"kind": "waiting"}, {"kind": "step", "number", "title"}, or None."""
    try:
        steps = plan.parse(doc["plan"]) if doc.get("plan") else []
    except OwnItError:
        steps = []
    numbers = {s.number for s in steps}
    addressed = {row["resolves"] for row in history if not row["on_b"]}
    fix = next((e for e in doc["open"] if e["kind"] != "steer" and e["id"] not in addressed), None)
    committed = {row["step"] for row in history}
    todo = [s for s in steps if s.number not in committed]
    reject = open_reject(doc["open"])
    if fix:
        working_on = {"kind": "fix", "entry": fix}
    elif todo and reject:
        working_on = {"kind": "paused", "entry": reject}
    elif todo and unreviewed_count >= max_unverified:
        working_on = {"kind": "waiting"}
    elif todo:
        working_on = {"kind": "step", "number": todo[0].number, "title": todo[0].title}
    else:
        working_on = None
    highest = max(committed - {None}, default=-1)
    skipped = [s.number for s in steps if s.number not in committed and s.number < highest]
    return {"total": len(steps), "on_b": len(numbers & {r["step"] for r in history if r["on_b"]}),
            "working_on": working_on, "skipped": skipped}


def status(repo: GitRepo, feature: str, config: dict) -> dict:
    """What `ownit status` prints.

    pending   B..A, the commits awaiting review
    history   base..A, every commit of the feature, with on_b
    rejected  every reject entry, open or resolved: the commits A dropped
    done      every plan step committed, B = A, no open patch or reject
    interview the recorded signoff interview, if any
    coder     {"message", "t", "tool", "command"} while the coder's Claude Code waits on the engineer
    progress  {"total", "on_b", "working_on"}: plan steps, how many are on B, and what the coder is on
    """
    refs = state.refs(repo, feature)
    base = state.target(repo, feature)[1]
    pending = state.pending(repo, feature)
    on_b = set(repo.out("rev-list", f"{base}..{refs['b']}").split())
    history = [{**_row(repo, feature, sha), "on_b": sha in on_b}
               for sha in repo.out("rev-list", "--reverse", f"{base}..{refs['a']}").split()]
    try:
        doc = scoping.read(state.shared_dir(repo, feature))
        steps = {s.number for s in plan.parse(doc["plan"])}
    except OwnItError:
        doc, steps = {"open": [], "resolved": []}, set()  # not seeded yet
    blocking = [e for e in doc["open"] if e["kind"] != "steer"]
    committed = {row["step"] for row in history}
    dropped = dropped_by(repo, feature)
    rejected = [{**e, "subject": _subject(repo, e["sha"]),
                 "dropped": [{"commit": d, "step": trailers(repo, d)["step"], "subject": _subject(repo, d)}
                             for d in dropped.get(e["id"], [])]}
                for e in doc["open"] + doc["resolved"] if e["kind"] == "reject"]
    waiting = sum(1 for row in history if not row["on_b"] and row["verdict"] is None)
    progress = _progress(doc, history, waiting, int(config["max_unverified"]))
    return {
        "feature": feature,
        "target": state.target(repo, feature)[0],
        "refs": refs,
        "pending": [row for row in history if not row["on_b"]],
        "history": history,
        "open": doc["open"],
        "rejected": rejected,
        "resolved": doc["resolved"],
        "done": bool(steps) and steps <= committed and not pending and not blocking,
        "interview": interview.read(repo, feature),
        "coder": state.coder_waiting(repo, feature),
        "coder_idle": state.coder_idle(repo, feature),
        "progress": progress,
        "window": {"unreviewed": waiting, "ahead": len(pending), "max": int(config["max_unverified"])},
    }
