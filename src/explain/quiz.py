"""quiz/<sha>.json: the approval quiz for one commit (docs/FLOW.md card 7).

When the engineer presses Approve, the explain agent first quizzes them on the
commit: multiple-choice questions aimed at their blind spots (the spec summary
in scoping.md, their patches and rejects, the codebase, the commit itself), and
an open question after every miss until the point is understood. The agent
decides when they pass and records it with `explain quiz`; the panel records
the approval only after that. Approving is still the engineer's own act: the
agent can record a quiz but never a verdict.

    {"result": "pass", "t": "2026-11-04T10:00:00Z", "asked": 3, "missed": 1,
     "summary": "Understood the v1 load path after one miss on the default."}
"""

import json
import os

from explain import commits, lock, state
from explain.errors import EXIT_USAGE, ExplainError, utc_now
from explain.gitops import GitRepo

RESULTS = ("pass", "fail")
QUIZ_DIR = "quiz"


def _path(repo: GitRepo, feature: str, sha: str) -> str:
    return os.path.join(state.shared_dir(repo, feature), QUIZ_DIR, f"{sha}.json")


def put(repo: GitRepo, feature: str, sha: str, result: str, summary: str, asked: int = 0, missed: int = 0) -> dict:
    """Record the quiz for a commit awaiting review. Refused for a commit not in B..A."""
    if result not in RESULTS:
        raise ExplainError(EXIT_USAGE, f"result must be one of {', '.join(RESULTS)}")
    if not summary.strip():
        raise ExplainError(EXIT_USAGE, "the quiz summary is empty")
    if asked < 0 or missed < 0 or missed > asked:
        raise ExplainError(EXIT_USAGE, "asked and missed must be counts, with missed <= asked")
    sha = commits.full_sha(repo, sha)
    if sha not in state.pending(repo, feature):
        raise ExplainError(EXIT_USAGE, f"{sha[:7]} is not awaiting review; only those are quizzed")
    record = {"result": result, "t": utc_now(), "asked": asked, "missed": missed, "summary": summary.strip()}
    path = _path(repo, feature, sha)
    with lock.locked(state.shared_dir(repo, feature)):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
            json.dump(record, fh, indent=2)
        os.replace(path + ".tmp", path)
    return {"commit": sha, **record}


def read(repo: GitRepo, feature: str, sha: str) -> dict | None:
    try:
        with open(_path(repo, feature, sha), encoding="utf-8") as fh:
            data = json.load(fh)
    except (FileNotFoundError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("result") in RESULTS else None
