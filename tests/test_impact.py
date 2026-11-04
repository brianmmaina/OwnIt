"""`explain show`, status history, and the recorded interview (contract 3)."""

from pathlib import Path

from test_flow import code_step, git, repo, run, work  # noqa: F401 - repo is a fixture

from explain import impact, state
from explain.gitops import GitRepo

EXPLANATION = """Adds tags to Note.

## What could break

Old files without tags.

## Notes

- notes/model.py:7: one normalization rule, reused by every later step
- `notes/model.py:36` - old notes load with []
"""


def test_show_reports_symbols_uses_plan_and_tests(repo):  # noqa: F811
    c0 = code_step(repo, 0)["commit"]
    run("explanation", c0, "--feature", "tags", stdin=EXPLANATION)
    shown = run("show", c0, "--feature", "tags")
    assert shown["step"] == 0 and shown["title"] == "Add tags to the Note model"
    assert shown["parent"] == git(repo, "rev-parse", "main").stdout.strip()
    assert {f["path"] for f in shown["files"]} == {"notes/model.py", "tests/test_model.py"}
    symbols = {s["name"]: s["change"] for s in shown["symbols"] if s["file"] == "notes/model.py"}
    assert symbols["normalize_tag"] == "new" and symbols["Note.to_dict"] == "edited"
    assert "Note" not in symbols  # the methods changed, not the class line
    uses = [u for u in shown["used_by"] if u["symbol"] == "normalize_tag"]
    assert any(u["file"] == "notes/model.py" and "normalize_tag(raw)" in u["text"] for u in uses)
    assert shown["tests"]["changed"] == ["tests/test_model.py"]
    assert shown["plan"] == {"depends_on": [], "needed_by": [1, 2, 4], "touches": ["notes/model.py", "tests/test_model.py"],
                             "outside_touches": []}
    assert shown["notes"] == [
        {"file": "notes/model.py", "line": 7, "text": "one normalization rule, reused by every later step"},
        {"file": "notes/model.py", "line": 36, "text": "old notes load with []"},
    ]


def test_show_flags_files_outside_the_step(repo):  # noqa: F811
    code_step(repo, 0)
    (work(repo) / "notes" / "query.py").write_text("def with_tag():\n    return []\n")
    c1 = code_step(repo, 1)["commit"]
    shown = run("show", c1, "--feature", "tags")
    assert shown["plan"]["outside_touches"] == ["notes/query.py"]
    assert {"name": "with_tag", "kind": "function", "file": "notes/query.py", "line": 1, "end": 2,
            "change": "new"} in shown["symbols"]


def test_notes_ignore_other_sections():
    assert impact.notes("## Notes\n- a.py:3: x\n## Later\n- b.py:4: y") == [{"file": "a.py", "line": 3, "text": "x"}]
    assert impact.notes("no notes here") == [] and impact.notes(None) == []


def test_status_history_tracks_b_rejects_and_done(repo):  # noqa: F811
    c0 = code_step(repo, 0)["commit"]
    c1 = code_step(repo, 1)["commit"]
    run("verdict", c0, "approve", "--feature", "tags")
    status = run("status", "--feature", "tags")
    assert [(r["commit"], r["on_b"]) for r in status["history"]] == [(c0, True), (c1, False)]
    assert [r["commit"] for r in status["pending"]] == [c1] and status["done"] is False

    run("verdict", c1, "reject", "--note", "split on commas", "--feature", "tags")
    status = run("status", "--feature", "tags")
    assert [r["commit"] for r in status["history"]] == [c0]
    assert status["rejected"][0]["sha"] == c1[:7] and status["rejected"][0]["resolved_by"] is None

    redo = code_step(repo, 1, resolves="S1")["commit"]
    run("verdict", redo, "approve", "--feature", "tags")
    for n in (2, 3, 4, 5):
        run("verdict", code_step(repo, n)["commit"], "approve", "--feature", "tags")
    status = run("status", "--feature", "tags")
    assert status["done"] is True and status["rejected"][0]["resolved_by"] == redo[:7]


def test_attest_uses_the_recorded_interview(repo):  # noqa: F811
    c0 = code_step(repo, 0)["commit"]
    run("verdict", c0, "approve", "--feature", "tags")
    assert run("attest", "--interview", "passed", "--feature", "tags")["code"] == 2  # nothing recorded
    recorded = run("interview", "--assessment", "pass", "--summary", "Knew the normalization.", "--feature", "tags")
    assert recorded["b"] == c0
    assert run("status", "--feature", "tags")["interview"]["current"] is True

    c1 = code_step(repo, 1)["commit"]
    run("verdict", c1, "approve", "--feature", "tags")  # B moved: the interview is stale
    assert run("status", "--feature", "tags")["interview"]["current"] is False
    assert run("attest", "--interview", "passed", "--feature", "tags")["code"] == 3

    run("interview", "--assessment", "pass", "--summary", "Knew the normalization and the flag.", "--feature", "tags")
    stamp = run("attest", "--interview", "passed", "--feature", "tags")["commit"]
    note = git(repo, "notes", "--ref=refs/notes/explain", "show", stamp).stdout
    assert "Knew the normalization and the flag." in note
    shared = Path(state.shared_dir(GitRepo(str(repo)), "tags"))
    assert (shared / state.INTERVIEW_FILE).exists()


def test_progress_says_what_the_coder_is_on(repo):  # noqa: F811
    progress = run("status", "--feature", "tags")["progress"]
    assert progress["total"] == 6 and progress["on_b"] == 0
    assert progress["working_on"] == {"kind": "step", "number": 0, "title": "Add tags to the Note model"}
    c0 = code_step(repo, 0)["commit"]
    code_step(repo, 1)
    assert run("status", "--feature", "tags")["progress"]["working_on"] == {"kind": "waiting"}
    run("verdict", c0, "patch", "--note", "dedupe", "--feature", "tags")
    working = run("status", "--feature", "tags")["progress"]["working_on"]
    assert working["kind"] == "fix" and working["entry"]["id"] == "S1"
