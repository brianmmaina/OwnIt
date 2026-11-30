"""The approval quiz: the explain agent records it per commit; status, show and the attestation note carry it."""

import pytest
from test_flow import code_step, repo, run  # noqa: F401 - repo is a fixture


def test_quiz_is_recorded_and_reported(repo):  # noqa: F811
    c0 = code_step(repo, 0)["commit"]
    assert run("status", "--feature", "tags")["pending"][0]["quiz"] is None
    result = run("quiz", c0[:7], "--result", "pass", "--asked", "3", "--missed", "1",
                 "--summary", "Missed the default for old notes, then explained it.", "--feature", "tags")
    assert result["commit"] == c0 and result["result"] == "pass"
    assert run("status", "--feature", "tags")["pending"][0]["quiz"] == "pass"
    assert run("show", c0, "--feature", "tags")["quiz"]["missed"] == 1


@pytest.mark.parametrize("argv", [
    ["--result", "pass", "--summary", " "],  # empty summary
    ["--result", "pass", "--summary", "x", "--asked", "1", "--missed", "2"],  # more misses than questions
])
def test_bad_quizzes_are_refused(repo, argv):  # noqa: F811
    c0 = code_step(repo, 0)["commit"]
    assert run("quiz", c0, *argv, "--feature", "tags")["code"] == 2


def test_only_commits_awaiting_review_are_quizzed(repo):  # noqa: F811
    c0 = code_step(repo, 0)["commit"]
    run("verdict", c0, "approve", "--feature", "tags")
    assert run("quiz", c0, "--result", "pass", "--summary", "late", "--feature", "tags")["code"] == 2


def test_the_attestation_note_holds_the_quiz(repo):  # noqa: F811
    c0 = code_step(repo, 0)["commit"]
    run("quiz", c0, "--result", "pass", "--asked", "2", "--summary", "Solid on the model change.", "--feature", "tags")
    run("verdict", c0, "approve", "--feature", "tags")
    # The fixture plan has more steps; attest needs them all, so check the note text through the record builder.
    from ownit import attest, scoping, state
    from ownit.gitops import GitRepo

    r = GitRepo(str(repo))
    doc = scoping.read(state.shared_dir(r, "tags"))
    note = attest._record(r, "tags", doc, [c0], "me@x", "fine")
    assert "Pre-flight check: pass (2 asked, 0 missed). Solid on the model change." in note


def test_approve_needs_a_passed_quiz(repo, monkeypatch):  # noqa: F811
    import json

    (repo / ".ownit" / "config.json").write_text(json.dumps({"integration_branch": "main", "require_quiz": True}))
    c0 = code_step(repo, 0)["commit"]
    assert run("verdict", c0, "approve", "--feature", "tags")["code"] == 3  # no quiz yet
    run("quiz", c0, "--result", "fail", "--asked", "2", "--missed", "2", "--summary", "Not yet.", "--feature", "tags")
    assert run("verdict", c0, "approve", "--feature", "tags")["code"] == 3  # a failed quiz does not count
    run("quiz", c0, "--result", "pass", "--asked", "2", "--summary", "Got it.", "--feature", "tags")
    assert run("verdict", c0, "approve", "--feature", "tags")["b"] == c0


def test_force_approves_without_a_quiz(repo):  # noqa: F811
    import json

    (repo / ".ownit" / "config.json").write_text(json.dumps({"integration_branch": "main", "require_quiz": True}))
    c0 = code_step(repo, 0)["commit"]
    assert run("verdict", c0, "approve", "--force", "--feature", "tags")["b"] == c0


def test_engineer_notes_carry_across_features(repo):  # noqa: F811
    assert run("engineer", "--feature", "tags")["entries"] == []
    run("engineer", "--kind", "shaky", "--text", "how load()  treats\nv1 files", "--feature", "tags")
    run("engineer", "--kind", "solid", "--text", "argparse", "--feature", "tags")
    entries = run("engineer")["entries"]
    assert [(e["kind"], e["feature"], e["text"]) for e in entries] == [
        ("shaky", "tags", "how load() treats v1 files"), ("solid", "tags", "argparse")]
    assert run("engineer", "--kind", "great", "--text", "x", "--feature", "tags")["code"] == 2
    assert run("engineer", "--kind", "solid", "--text", " ", "--feature", "tags")["code"] == 2


def _answer(c, n, correct, round_no=1, kind="first", scope="function", **extra):
    argv = ["quiz", c, "--answer", "true", "--round", str(round_no), "--kind", kind, "--scope", scope,
            "--statement", f"statement {n}", "--correct", "true" if correct else "false",
            "--where", f"src/notes.py:{n}", "--feature", "tags"]
    for key, value in extra.items():
        argv += [f"--{key}", value]
    return run(*argv)


def test_answers_build_rounds_and_scores(repo):  # noqa: F811
    c0 = code_step(repo, 0)["commit"]
    for n, ok in enumerate([True, False, True, True, False], 1):
        last = _answer(c0, n, ok, explanation="load() fills defaults.", confidence="sure")
    assert last["score"] == "3/5" and last["passing"] is False
    shown = run("show", c0, "--feature", "tags")
    assert shown["quiz"] is None  # still running: no result yet, so no approval
    assert [q["correct"] for q in shown["quiz_rounds"][0]["questions"]] == [True, False, True, True, False]
    # retest the two misses
    _answer(c0, 6, True, round_no=2, kind="retest-missed")
    second = _answer(c0, 7, True, round_no=2, kind="retest-missed")
    assert second["score"] == "2/2" and second["passing"] is True
    done = run("quiz", c0, "--result", "pass", "--summary", "Cleared both misses.", "--feature", "tags")
    assert (done["asked"], done["missed"]) == (7, 2)
    assert [r["kind"] for r in done["rounds"]] == ["first", "retest-missed"]
    assert run("status", "--feature", "tags")["pending"][0]["quiz"] == "pass"


def test_a_pass_the_recorded_answers_contradict_is_refused(repo):  # noqa: F811
    c0 = code_step(repo, 0)["commit"]
    for n, ok in enumerate([True, False, False, False, False], 1):
        _answer(c0, n, ok)
    refused = run("quiz", c0, "--result", "pass", "--summary", "They got it.", "--feature", "tags")
    assert refused["code"] == 2 and "1/5" in refused["error"]
    assert run("show", c0, "--feature", "tags")["quiz"] is None  # nothing recorded: no approval follows
    # The retest decides once it is answered; a failed one still cannot be called a pass.
    _answer(c0, 6, True, round_no=2, kind="retest-commit")
    _answer(c0, 7, False, round_no=2, kind="retest-commit")
    assert run("quiz", c0, "--result", "pass", "--summary", "x", "--feature", "tags")["code"] == 2
    assert run("quiz", c0, "--result", "fail", "--summary", "Two failed rounds.", "--feature", "tags")["result"] == "fail"


@pytest.mark.parametrize("right, asked, ok", [(4, 5, True), (3, 5, False), (3, 3, True), (2, 3, False),
                                              (3, 4, False), (4, 4, True), (8, 10, True), (0, 0, False)])
def test_eighty_percent_or_more_passes(right, asked, ok):
    from ownit import quiz

    assert quiz.passed(right, asked) is ok


def test_bad_answers_are_refused(repo):  # noqa: F811
    c0 = code_step(repo, 0)["commit"]
    assert _answer(c0, 1, True, round_no=2)["code"] == 2  # round 2 before round 1
    _answer(c0, 1, True)
    assert _answer(c0, 2, True, kind="retest-commit")["code"] == 2  # round 1 is a first round
    assert run("quiz", c0, "--answer", "true", "--feature", "tags")["code"] == 2  # no scope, statement, correct
    assert run("quiz", c0, "--answer", "true", "--result", "pass", "--summary", "x", "--scope", "file",
               "--statement", "s", "--correct", "true", "--feature", "tags")["code"] == 2  # both at once


def test_a_new_attempt_keeps_the_earlier_one_in_the_log(repo):  # noqa: F811
    c0 = code_step(repo, 0)["commit"]
    _answer(c0, 1, False)
    run("quiz", c0, "--result", "fail", "--summary", "Stopped early.", "--feature", "tags")
    _answer(c0, 2, True)  # Approve again: round 1 of a new attempt
    assert len(run("show", c0, "--feature", "tags")["quiz_rounds"][0]["questions"]) == 1
    log = run("quiz-log", "--feature", "tags")["text"]
    assert "Stopped early." in log and "statement 1" in log and "statement 2" in log
    assert log.index("statement 1") < log.index("statement 2")


def test_quiz_log_is_written_and_copied(repo, tmp_path):  # noqa: F811
    c0 = code_step(repo, 0)["commit"]
    _answer(c0, 1, True, why="I read load().", confidence="fairly sure")
    out = tmp_path / "research" / "quiz-log.md"
    result = run("quiz-log", "--out", str(out), "--feature", "tags")
    text = out.read_text(encoding="utf-8")
    assert text == result["text"]
    assert '1. [function] · src/notes.py:1 · "statement 1" · you: true (fairly sure) · right' in text
    assert "Why: I read load()." in text
    with open(result["path"], encoding="utf-8") as fh:
        assert fh.read() == text


def test_quiz_questions_setting(repo):  # noqa: F811
    assert run("config")["settings"]["quiz_questions"] == 5
    assert run("config", "--set", "quiz_questions=7")["settings"]["quiz_questions"] == 7
    assert run("config", "--set", "quiz_questions=2")["code"] == 2
    assert run("config", "--set", "quiz_questions=11")["code"] == 2


@pytest.mark.parametrize("asked, missed, size", [(0, 0, "unknown"), (10, 0, "none"), (5, 1, "refresher"),
                                                 (15, 3, "refresher"), (5, 2, "full"), (10, 3, "full"),
                                                 (20, 4, "full")])
def test_signoff_size_follows_first_try_misses(asked, missed, size):
    from ownit import quiz

    assert quiz.signoff_size(asked, missed) == size


def test_first_try_misses_count_only_the_first_round_of_approved_commits(repo):  # noqa: F811
    c0 = code_step(repo, 0)["commit"]
    for n, ok in enumerate([True, False, True, True, True], 1):
        _answer(c0, n, ok, confidence="sure")
    _answer(c0, 6, True, round_no=2, kind="retest-missed")  # a retest's answers are not first tries
    run("quiz", c0, "--result", "pass", "--summary", "Cleared it.", "--feature", "tags")
    run("verdict", c0, "approve", "--feature", "tags")
    assert run("quiz-misses", "--feature", "tags")["size"] == "refresher"  # 1 of 5

    c1 = code_step(repo, 1)["commit"]
    _answer(c1, 1, False, why="guessed")  # the first attempt's first round counts...
    run("quiz", c1, "--result", "fail", "--summary", "Stopped.", "--feature", "tags")
    for n in (2, 3, 3):
        _answer(c1, n, True)  # ...not the retake's
    run("quiz", c1, "--result", "pass", "--summary", "Got it.", "--feature", "tags")
    run("verdict", c1, "approve", "--feature", "tags")
    c2 = code_step(repo, 2)["commit"]
    _answer(c2, 1, False)  # not approved yet: not counted

    result = run("quiz-misses", "--feature", "tags")
    assert (result["quizzed"], result["asked"], result["missed"], result["size"]) == (2, 6, 2, "full")
    assert [(m["commit"], m["statement"], m["answer"]) for m in result["misses"]] == [
        (c0, "statement 2", "true"), (c1, "statement 1", "true")]
    assert result["misses"][0]["confidence"] == "sure" and result["misses"][1]["why"] == "guessed"
