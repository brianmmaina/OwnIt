"""quiz/<sha>.json: the pre-flight check for one commit (docs/FLOW.md card 7). The UI calls it the
pre-flight check; the code, CLI (`ownit quiz`) and record names still say quiz.

When the engineer presses Approve, the explain agent quizzes them on the commit:
rounds of true/false questions, narrow to broad (a function, then a file or how
pieces connect, then the whole commit), each with a short explanation and where
to look. 80% or more passes; a round below that is followed by a retest (of the
misses, or of the whole commit). The agent records every answer as it comes in
(`ownit quiz <sha> --answer ...`), then the outcome (`ownit quiz <sha>
--result ...`). The panel records the approval only after a pass. Approving is
still the engineer's own act: the agent can record a quiz but never a verdict.

    {"result": "pass", "t": "2026-11-04T10:00:00Z", "asked": 7, "missed": 2,
     "summary": "Understood the v1 load path after one miss on the default.",
     "rounds": [{"kind": "first", "t": "...", "score": "3/5", "questions": [
         {"scope": "function", "explanation": "...", "where": "src/x.py:40-42",
          "statement": "...", "answer": "true", "correct": false,
          "confidence": "sure", "why": "...", "t": "..."}, ...]}, ...],
     "earlier": [<an earlier attempt's record, same shape>]}

A pass is refused when the answers recorded for the attempt say otherwise: its
last round must be 80% or more right. (With no answers recorded there is nothing
to check; the panel records every answer of the rounds it asks.)

`rounds` and `earlier` are optional. A record without `result` is a quiz still
running: read() ignores it, rounds() returns its answers so far. Every write
also rewrites quiz-log.md in the feature's shared dir: the answers as a page.
"""

import json
import os

from ownit import commits, lock, state
from ownit.errors import EXIT_USAGE, OwnItError, utc_now
from ownit.gitops import GitRepo

RESULTS = ("pass", "fail")
KINDS = ("first", "retest-missed", "retest-commit")
SCOPES = ("function", "file", "commit")
CONFIDENCE = ("guess", "fairly sure", "sure")
QUIZ_DIR = "quiz"
LOG_NAME = "quiz-log.md"
PASS_PERCENT = 80


def _path(repo: GitRepo, feature: str, sha: str) -> str:
    return os.path.join(state.shared_dir(repo, feature), QUIZ_DIR, f"{sha}.json")


def _awaiting_review(repo: GitRepo, feature: str, sha: str) -> str:
    sha = commits.full_sha(repo, sha)
    if sha not in state.pending(repo, feature):
        raise OwnItError(EXIT_USAGE, f"{sha[:7]} is not awaiting review; only those are quizzed")
    return sha


def put(repo: GitRepo, feature: str, sha: str, result: str, summary: str, asked: int = 0, missed: int = 0) -> dict:
    """Record the outcome of the quiz for a commit awaiting review. Refused for a commit not in B..A.
    With no counts given, asked and missed are counted from the answers recorded in its rounds."""
    if result not in RESULTS:
        raise OwnItError(EXIT_USAGE, f"result must be one of {', '.join(RESULTS)}")
    if not summary.strip():
        raise OwnItError(EXIT_USAGE, "the quiz summary is empty")
    if asked < 0 or missed < 0 or missed > asked:
        raise OwnItError(EXIT_USAGE, "asked and missed must be counts, with missed <= asked")
    sha = _awaiting_review(repo, feature, sha)
    path = _path(repo, feature, sha)
    with lock.locked(state.shared_dir(repo, feature)):
        current = _current(path)
        rounds = [] if "result" in current else current.get("rounds", [])  # a finished attempt's rounds are not this one's
        if result == "pass" and rounds:
            # The answers are on record, so the core checks the claim: the round answered last decides (a first
            # round, or the retest after it), by the same 80% rule `--answer` reports as `passing`.
            last = rounds[-1]["questions"]
            right = sum(1 for q in last if q["correct"])
            if not passed(right, len(last)):
                raise OwnItError(EXIT_USAGE, f"the last recorded round is {right}/{len(last)}, below {PASS_PERCENT}%: "
                                             "that is not a pass. Retest, or record --result fail")
        if rounds and not asked:
            asked = sum(len(r["questions"]) for r in rounds)
            missed = sum(1 for r in rounds for q in r["questions"] if not q["correct"])
        record = {"result": result, "t": utc_now(), "asked": asked, "missed": missed, "summary": summary.strip()}
        if rounds:
            record["rounds"] = rounds
        earlier = current.get("earlier", []) + ([_without_earlier(current)] if "result" in current else [])
        if earlier:
            record["earlier"] = earlier
        _write(repo, feature, path, record)
    return {"commit": sha, **_without_earlier(record)}


def read(repo: GitRepo, feature: str, sha: str) -> dict | None:
    """The commit's latest finished quiz, or None (no quiz, or one still running)."""
    data = lock.read_json(_path(repo, feature, sha))
    return _without_earlier(data) if isinstance(data, dict) and data.get("result") in RESULTS else None


def passed(right: int, asked: int) -> bool:
    """80% or more right: 4 of 5, 3 of 3, 4 of 4, 8 of 10."""
    return asked > 0 and right * 100 >= asked * PASS_PERCENT


def answer(repo: GitRepo, feature: str, sha: str, round_no: int, kind: str, scope: str, statement: str,
           given: str, correct: bool, where: str = "", explanation: str = "", confidence: str | None = None,
           why: str = "") -> dict:
    """Record one answered question in round `round_no` (1-based) of the quiz for a commit in B..A.
    round_no is the current round, or the next one, which starts it as `kind`. Round 1 on a commit whose
    quiz already has a result starts a new attempt; the finished one moves to `earlier`."""
    if kind not in KINDS:
        raise OwnItError(EXIT_USAGE, f"kind must be one of {', '.join(KINDS)}")
    if scope not in SCOPES:
        raise OwnItError(EXIT_USAGE, f"scope must be one of {', '.join(SCOPES)}")
    if confidence is not None and confidence not in CONFIDENCE:
        raise OwnItError(EXIT_USAGE, f"confidence must be one of {', '.join(CONFIDENCE)}")
    if not statement.strip() or not given.strip():
        raise OwnItError(EXIT_USAGE, "the statement and the answer must not be empty")
    sha = _awaiting_review(repo, feature, sha)
    path = _path(repo, feature, sha)
    with lock.locked(state.shared_dir(repo, feature)):
        record = _current(path)
        if "result" in record:
            if round_no != 1:
                raise OwnItError(EXIT_USAGE, f"the quiz for {sha[:7]} already has a result; a new attempt starts at round 1")
            record = {"earlier": [*record.get("earlier", []), _without_earlier(record)]}
        rounds = record.setdefault("rounds", [])
        if round_no == len(rounds) + 1:
            rounds.append({"kind": kind, "t": utc_now(), "score": "0/0", "questions": []})
        elif not 1 <= round_no <= len(rounds):
            allowed = f"{len(rounds)} or {len(rounds) + 1}" if rounds else "1"
            raise OwnItError(EXIT_USAGE, f"round must be {allowed}, got {round_no}")
        current = rounds[round_no - 1]
        if current["kind"] != kind:
            raise OwnItError(EXIT_USAGE, f"round {round_no} is a {current['kind']} round, not {kind}")
        question = {"scope": scope, "explanation": " ".join(explanation.split()), "where": where.strip(),
                    "statement": statement.strip(), "answer": given.strip(), "correct": correct,
                    "confidence": confidence, "why": " ".join(why.split()), "t": utc_now()}
        current["questions"].append(question)
        right = sum(1 for q in current["questions"] if q["correct"])
        current["score"] = f"{right}/{len(current['questions'])}"
        _write(repo, feature, path, record)
    return {"commit": sha, "round": round_no, "kind": kind, "score": current["score"],
            "passing": passed(right, len(current["questions"])), "question": question}


# The signoff interview is sized by first-try misses (issue 15): none, a few (a refresher, one question per miss),
# or more (a full quiz on what was missed).
REFRESHER_SHARE = 20  # at most this percent of first-round questions missed...
REFRESHER_MAX = 3  # ...and at most this many


def signoff_size(asked: int, missed: int) -> str:
    """"none" (no signoff questions), "refresher", "full", or "unknown" when no answers were logged (quizzes recorded
    before rounds existed, or require_quiz off): the interview then falls back to sizing by the commits."""
    if asked == 0:
        return "unknown"
    if missed == 0:
        return "none"
    if missed <= REFRESHER_MAX and missed * 100 <= asked * REFRESHER_SHARE:
        return "refresher"
    return "full"


def first_try(repo: GitRepo, feature: str) -> dict:
    """How the engineer did the first time they were quizzed on each approved commit (base..B, oldest first): the
    first round of the first attempt, before any teaching or retest. For the signoff interview and its panel.

        {"quizzed": 3, "asked": 15, "missed": 2, "size": "refresher",
         "misses": [{"commit", "scope", "where", "statement", "answer", "confidence", "why"}, ...]}
    """
    refs = state.refs(repo, feature)
    base = state.target(repo, feature)[1]
    quizzed = asked = 0
    misses = []
    for sha in repo.out("rev-list", "--reverse", f"{base}..{refs['b']}").split():
        data = lock.read_json(_path(repo, feature, sha))
        if not isinstance(data, dict):
            continue
        attempts = [*data.get("earlier", []), _without_earlier(data)]
        first = next((a["rounds"][0] for a in attempts if a.get("rounds")), None)
        if first is None or not first.get("questions"):
            continue
        quizzed += 1
        asked += len(first["questions"])
        misses += [{"commit": sha, **{k: q.get(k) for k in ("scope", "where", "statement", "answer", "confidence", "why")}}
                   for q in first["questions"] if not q.get("correct")]
    return {"quizzed": quizzed, "asked": asked, "missed": len(misses), "size": signoff_size(asked, len(misses)),
            "misses": misses}


def rounds(repo: GitRepo, feature: str, sha: str) -> list:
    """The rounds of the commit's latest attempt, finished or still running ([] when none)."""
    data = lock.read_json(_path(repo, feature, sha))
    return data.get("rounds", []) if isinstance(data, dict) else []


def _without_earlier(record: dict) -> dict:
    return {k: v for k, v in record.items() if k != "earlier"}


def _current(path: str) -> dict:
    data = lock.read_json(path)
    return data if isinstance(data, dict) else {}


def _write(repo: GitRepo, feature: str, path: str, record: dict) -> None:
    """Called under the shared dir's lock: the record, then the quiz log page."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    lock.write_atomic(path, json.dumps(record, indent=2))
    lock.write_atomic(log_path(repo, feature), render_log(repo, feature))


def log_path(repo: GitRepo, feature: str) -> str:
    return os.path.join(state.shared_dir(repo, feature), LOG_NAME)


def render_log(repo: GitRepo, feature: str) -> str:
    """Every recorded quiz of the feature as markdown, one section per attempt, oldest first."""
    directory = os.path.join(state.shared_dir(repo, feature), QUIZ_DIR)
    attempts = []
    for name in sorted(os.listdir(directory)) if os.path.isdir(directory) else []:
        data = lock.read_json(os.path.join(directory, name))
        if not (name.endswith(".json") and isinstance(data, dict)):
            continue
        sha = name[:-5]
        subject = repo.git("log", "-1", "--format=%s", sha, check=False).stdout.strip()
        for attempt in [*data.get("earlier", []), _without_earlier(data)]:
            attempts.append((_started(attempt), sha, subject, attempt))
    attempts.sort(key=lambda a: a[0])
    out = [f"# Pre-flight log: {feature}", ""]
    for _t, sha, subject, attempt in attempts:
        out += _render_attempt(sha, subject, attempt)
    if not attempts:
        out.append("No pre-flight answers recorded yet.")
    return "\n".join(out).rstrip() + "\n"


def _started(attempt: dict) -> str:
    return (attempt.get("rounds") or [{}])[0].get("t") or attempt.get("t") or ""


def _render_attempt(sha: str, subject: str, attempt: dict) -> list:
    lines = [f"## {sha[:7]} · {subject} · {attempt.get('result', 'in progress')}", ""]
    if attempt.get("summary"):
        lines += [attempt["summary"], ""]
    for number, r in enumerate(attempt.get("rounds", []), 1):
        lines += [f"### Round {number} ({r['kind']}) · {r['score']}", ""]
        for i, q in enumerate(r["questions"], 1):
            sure = f" ({q['confidence']})" if q.get("confidence") else ""
            where = f" · {q['where']}" if q.get("where") else ""
            lines.append(f"{i}. [{q['scope']}]{where} · \"{q['statement']}\" · you: {q['answer']}{sure} · "
                         f"{'right' if q['correct'] else 'wrong'}")
            if q.get("why"):
                lines.append(f"   Why: {q['why']}")
        lines.append("")
    return lines
