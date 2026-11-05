"""One file per commit awaiting or past review: commits/<sha>.md in the shared dir.

    # Commit 3b248a5 (step #1)

    ## Explanation

    <written by the explain agent through `explain explanation`>

    ## Verdict

    patch by bmmaina@bu.edu 2026-11-03T10:24:00Z -> S1

The verdict line is the only machine-read part: `<action> by <email> <utc>[ -> S<n>]`.
The commit's own trailers (Explain-Step, Explain-Resolves) are read from git.
"""

import os
import re

from explain import interview, lock, plan, scoping, state
from explain.errors import EXIT_USAGE, ExplainError, utc_now
from explain.gitops import GitRepo

NO_EXPLANATION = "_not explained yet_"
NO_VERDICT = "_awaiting review_"
_VERDICT = re.compile(r"^(?P<action>approve|patch|reject) by (?P<by>\S+) (?P<t>\S+)(?: -> (?P<entry>S\d+))?$")


def full_sha(repo: GitRepo, sha: str) -> str:
    proc = repo.git("rev-parse", "--verify", "-q", f"{sha}^{{commit}}", check=False)
    if proc.returncode != 0:
        raise ExplainError(EXIT_USAGE, f"no commit {sha!r}")
    return proc.stdout.strip()


def trailers(repo: GitRepo, sha: str) -> dict:
    """{"step": int | None, "resolves": "S<n>" | None} from the commit message."""
    out = repo.out("log", "-1", "--format=%(trailers:only,unfold)", sha)
    found = dict(line.split(": ", 1) for line in out.splitlines() if ": " in line)
    step = found.get("Explain-Step", "").lstrip("#")
    return {"step": int(step) if step.isdigit() else None, "resolves": found.get("Explain-Resolves") or None}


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
    explanation, _, verdict_part = rest.partition("\n## Verdict\n")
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
    path = _path(repo, feature, sha)
    with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(path + ".tmp", path)


def put_explanation(repo: GitRepo, feature: str, sha: str, text: str) -> None:
    """Write (or rewrite) the explanation; only for a commit awaiting review."""
    sha = full_sha(repo, sha)
    if sha not in state.pending(repo, feature):
        raise ExplainError(EXIT_USAGE, f"{sha[:7]} is not awaiting review in feature {feature!r}")
    if not text.strip():
        raise ExplainError(EXIT_USAGE, "the explanation is empty")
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
            "quiz": _quiz_result(repo, feature, sha)}


def _quiz_result(repo: GitRepo, feature: str, sha: str) -> str | None:
    from explain import quiz  # quiz imports this module

    record = quiz.read(repo, feature, sha)
    return record["result"] if record else None


def _progress(doc: dict, history: list[dict], pending: list[str], max_unverified: int) -> dict:
    """Where the feature stands, for the panel. working_on is the coder's next job as `explain next` would
    answer it: {"kind": "fix", "entry"}, {"kind": "waiting"}, {"kind": "step", "number", "title"}, or None."""
    try:
        steps = plan.parse(doc["plan"]) if doc.get("plan") else []
    except ExplainError:
        steps = []
    numbers = {s.number for s in steps}
    addressed = {row["resolves"] for row in history if not row["on_b"]}
    fix = next((e for e in doc["open"] if e["kind"] != "steer" and e["id"] not in addressed), None)
    committed = {row["step"] for row in history}
    todo = [s for s in steps if s.number not in committed]
    if fix:
        working_on = {"kind": "fix", "entry": fix}
    elif todo and len(pending) >= max_unverified:
        working_on = {"kind": "waiting"}
    elif todo:
        working_on = {"kind": "step", "number": todo[0].number, "title": todo[0].title}
    else:
        working_on = None
    return {"total": len(steps), "on_b": len(numbers & {r["step"] for r in history if r["on_b"]}),
            "working_on": working_on}


def status(repo: GitRepo, feature: str, config: dict) -> dict:
    """What `explain status` prints.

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
    except ExplainError:
        doc, steps = {"open": [], "resolved": []}, set()  # not seeded yet
    blocking = [e for e in doc["open"] if e["kind"] != "steer"]
    committed = {row["step"] for row in history}
    progress = _progress(doc, history, pending, int(config["max_unverified"]))
    return {
        "feature": feature,
        "target": state.target(repo, feature)[0],
        "refs": refs,
        "pending": [row for row in history if not row["on_b"]],
        "history": history,
        "open": doc["open"],
        "rejected": [e for e in doc["open"] + doc["resolved"] if e["kind"] == "reject"],
        "done": bool(steps) and steps <= committed and not pending and not blocking,
        "interview": interview.read(repo, feature),
        "coder": state.coder_waiting(repo, feature),
        "progress": progress,
        "window": {"unreviewed": len(pending), "max": int(config["max_unverified"])},
    }
