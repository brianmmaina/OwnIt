"""interview.md: the explainer's summary of the signoff interview.

The explain agent records it with `explain interview` when the interview ends;
`explain attest` uses it as the record when no --summary is given. Passing is
still the engineer's call: the assessment is the agent's opinion, and only the
engineer runs attest.

    # Interview

    assessment: pass
    b: <B's sha when the interview ended>
    t: 2026-11-04T10:00:00Z

    <summary>

An interview is about the code as it was: once B moves, it is stale. The
stamp commit that attesting adds on top of it does not count (it changes no
code); the interview is then `attested`.
"""

import os
import re

from explain import gsa, lock, state
from explain.errors import EXIT_USAGE, ExplainError, utc_now
from explain.gitops import GitRepo

ASSESSMENTS = ("pass", "fail")
_FIELD = re.compile(r"^(assessment|b|t): (\S+)$")
_LIST = re.compile(r"^(tradeoff|risk): (.+)$")


def _path(repo: GitRepo, feature: str) -> str:
    return os.path.join(state.shared_dir(repo, feature), state.INTERVIEW_FILE)


def put(repo: GitRepo, feature: str, assessment: str, summary: str, tradeoffs: list[str] | None = None,
        risks: list[str] | None = None) -> dict:
    """tradeoffs / risks: what the engineer acknowledged in the interview, one line each (GSA trailers)."""
    tradeoffs = [gsa.single_line("trade-off", t) for t in tradeoffs or [] if t.strip()]
    risks = [gsa.single_line("risk", r) for r in risks or [] if r.strip()]
    if assessment not in ASSESSMENTS:
        raise ExplainError(EXIT_USAGE, f"assessment must be one of {', '.join(ASSESSMENTS)}")
    if not summary.strip():
        raise ExplainError(EXIT_USAGE, "the interview summary is empty")
    record = {"assessment": assessment, "b": state.refs(repo, feature)["b"], "t": utc_now(),
              "summary": summary.strip(), "tradeoffs": tradeoffs, "risks": risks}
    lists = "".join(f"tradeoff: {t}\n" for t in tradeoffs) + "".join(f"risk: {r}\n" for r in risks)
    with lock.locked(state.shared_dir(repo, feature)):
        lock.write_atomic(_path(repo, feature), f"# Interview\n\nassessment: {assessment}\nb: {record['b']}\n"
                          f"t: {record['t']}\n{lists}\n{record['summary']}\n")
    return record


def read(repo: GitRepo, feature: str) -> dict | None:
    """The recorded interview with `current` (B has not moved since, apart from its stamp commit) and `attested`
    (the stamp commit's sha once it is attested, else None), or None."""
    try:
        with open(_path(repo, feature), encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        return None
    _title, _, body = text.partition("\n\n")
    head, _, summary = body.partition("\n\n")
    fields = {m[1]: m[2] for m in map(_FIELD.match, head.splitlines()) if m}
    if "assessment" not in fields or "b" not in fields:
        return None
    lists = [m for m in map(_LIST.match, head.splitlines()) if m]
    b = state.refs(repo, feature)["b"]
    attested = b if b != fields["b"] and gsa.stamped(repo, b) == fields["b"] else None
    return {"assessment": fields["assessment"], "b": fields["b"], "t": fields.get("t"), "summary": summary.strip(),
            "tradeoffs": [m[2] for m in lists if m[1] == "tradeoff"], "risks": [m[2] for m in lists if m[1] == "risk"],
            "current": fields["b"] == b or attested is not None, "attested": attested}
