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
    from explain import attest, scoping, state
    from explain.gitops import GitRepo

    r = GitRepo(str(repo))
    doc = scoping.read(state.shared_dir(r, "tags"))
    note = attest._record(r, "tags", doc, [c0], "me@x", "fine")
    assert "Approval quiz: pass (2 asked, 0 missed). Solid on the model change." in note
