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


def test_approve_needs_a_passed_quiz(repo, monkeypatch):  # noqa: F811
    import json

    (repo / ".explain" / "config.json").write_text(json.dumps({"integration_branch": "main", "require_quiz": True}))
    c0 = code_step(repo, 0)["commit"]
    assert run("verdict", c0, "approve", "--feature", "tags")["code"] == 3  # no quiz yet
    run("quiz", c0, "--result", "fail", "--asked", "2", "--missed", "2", "--summary", "Not yet.", "--feature", "tags")
    assert run("verdict", c0, "approve", "--feature", "tags")["code"] == 3  # a failed quiz does not count
    run("quiz", c0, "--result", "pass", "--asked", "2", "--summary", "Got it.", "--feature", "tags")
    assert run("verdict", c0, "approve", "--feature", "tags")["b"] == c0


def test_force_approves_without_a_quiz(repo):  # noqa: F811
    import json

    (repo / ".explain" / "config.json").write_text(json.dumps({"integration_branch": "main", "require_quiz": True}))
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
