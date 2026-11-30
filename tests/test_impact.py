"""`ownit show`, status history, and the recorded interview (contract 3)."""

import os
from pathlib import Path

from test_flow import code_step, git, repo, run, work  # noqa: F401 - repo is a fixture

from ownit import impact, state
from ownit.gitops import GitRepo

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

    run("verdict", c1, "reject", "--reason", "bug", "--note", "split on commas", "--feature", "tags")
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
    assert run("attest", "--no-transcript-ok", "--interview", "passed", "--feature", "tags")["code"] == 2  # nothing recorded
    recorded = run("interview", "--assessment", "pass", "--summary", "Knew the normalization.", "--feature", "tags")
    assert recorded["b"] == c0
    assert run("status", "--feature", "tags")["interview"]["current"] is True
    assert run("status", "--feature", "tags")["interview"]["attested"] is None

    c1 = code_step(repo, 1)["commit"]
    run("verdict", c1, "approve", "--feature", "tags")  # B moved: the interview is stale
    assert run("status", "--feature", "tags")["interview"]["current"] is False
    assert run("attest", "--no-transcript-ok", "--interview", "passed", "--feature", "tags")["code"] == 3

    run("interview", "--assessment", "pass", "--summary", "Knew the normalization and the flag.", "--feature", "tags")
    stamp = run("attest", "--no-transcript-ok", "--interview", "passed", "--feature", "tags")["commit"]
    note = git(repo, "notes", "--ref=refs/notes/ownit", "show", stamp).stdout
    assert "Knew the normalization and the flag." in note
    shared = Path(state.shared_dir(GitRepo(str(repo)), "tags"))
    assert (shared / state.INTERVIEW_FILE).exists()

    # The stamp moved B but changed no code: the interview is attested, not out of date, and a second stamp is refused.
    after = run("status", "--feature", "tags")["interview"]
    assert after["current"] is True and after["attested"] == stamp
    again = run("attest", "--no-transcript-ok", "--interview", "passed", "--feature", "tags")
    assert again["code"] == 3 and "already attested" in again["error"]
    assert git(repo, "rev-parse", "refs/heads/ownit/tags").stdout.strip() == stamp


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


def test_explain_test_runs_at_the_commit_in_a_scratch_copy(repo):  # noqa: F811
    import json
    import sys

    py = f'"{sys.executable}" -c'  # portable across shells, Windows included
    c0 = code_step(repo, 0)["commit"]
    cfg = repo / ".ownit" / "config.json"
    check = f"{py} \"import pathlib; assert pathlib.Path('notes/model.py').exists(); print('ok')\""
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "test_command": check}))
    passed = run("test", c0, "--feature", "tags")
    assert passed["ran"] is True and passed["passed"] is True and passed["exit_code"] == 0 and "ok" in passed["tail"]
    assert run("status", "--feature", "tags")["pending"][0]["tests_run"] is True
    assert run("show", c0, "--feature", "tags")["tests_run"]["command"] == check
    broken = f"{py} \"print('broken'); raise SystemExit(3)\""
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "test_command": broken}))
    failed = run("test", c0, "--feature", "tags")
    assert failed["ran"] is True and failed["passed"] is False and failed["exit_code"] == 3 and "broken" in failed["tail"]
    assert "ownit-test-" not in git(repo, "worktree", "list").stdout  # the scratch copy is gone
    missing = f"{py} \"raise SystemExit('No module named pytest')\""
    cfg.write_text(json.dumps({**json.loads(cfg.read_text()), "test_command": missing}))
    unrun = run("test", c0, "--feature", "tags")
    assert unrun["ran"] is False and unrun["passed"] is False  # could not run: not a failure of the commit
    assert run("status", "--feature", "tags")["pending"][0]["tests_run"] is None


def test_a_failure_that_mentions_a_missing_module_is_a_failure():
    """Only a missing runner means "could not run": a commit that breaks an import must read as failed."""
    import time

    from ownit import testing

    broken = "FAIL src/app.test.js\n  Cannot find module './tags' from 'src/app.js'\nTests: 1 failed, 1 total"
    record = testing._record("npm test", 1, broken, time.monotonic())
    assert record["ran"] is True and record["passed"] is False
    shell = "tests/run.sh: line 3: frobnicate: command not found\n" + "FAILED tests/test_x.py::test_y\n" * 3
    assert testing._record("pytest -q", 1, shell, time.monotonic())["ran"] is True
    # The runner itself is missing: sh's exit code, cmd.exe's one line, python -m pytest without pytest.
    assert testing._record("jest", 127, "sh: 1: jest: not found", time.monotonic())["ran"] is False
    cmd = "'jest' is not recognized as an internal or external command,\noperable program or batch file."
    assert testing._record("jest", 1, cmd, time.monotonic())["ran"] is False
    assert testing._record("python -m pytest", 1, "No module named pytest", time.monotonic())["ran"] is False
    assert testing._record("python -m pytest", 5, "no tests ran in 0.01s", time.monotonic())["ran"] is False


def test_tests_import_the_code_under_test_not_an_editable_install(tmp_path, monkeypatch):
    """The tests run with the main checkout's virtualenv, where `pip install -e .` points at the main checkout:
    PYTHONPATH puts the tested folder (and its src/) ahead of that."""
    from ownit import testing

    (tmp_path / "src").mkdir()
    monkeypatch.setenv("PYTHONPATH", "elsewhere")
    env = testing._env(str(tmp_path))
    assert env["PYTHONPATH"].split(os.pathsep) == [str(tmp_path), str(tmp_path / "src"), "elsewhere"]
    assert env["CI"] == "1"
    monkeypatch.delenv("PYTHONPATH")
    (tmp_path / "src").rmdir()
    assert testing._env(str(tmp_path))["PYTHONPATH"] == str(tmp_path)


def test_an_explanation_may_have_its_own_verdict_heading(repo):  # noqa: F811
    c0 = code_step(repo, 0)["commit"]
    text = "What it does.\n\n## Verdict\n\nLooks fine.\n\n## Notes\n\n- notes/model.py:7: the rule"
    run("explanation", c0, "--feature", "tags", stdin=text)
    run("verdict", c0, "approve", "--feature", "tags")
    shown = run("show", c0, "--feature", "tags")
    assert shown["explanation"] == text and shown["verdict"]["action"] == "approve" and len(shown["notes"]) == 1


def test_test_command_is_guessed_from_the_commit(tmp_path, monkeypatch):
    from helpers import init_repo
    from ownit import testing

    root = init_repo(tmp_path / "proj")
    project = GitRepo(str(root))

    def guess(files):
        for name, text in files.items():
            (root / name).write_text(text)
        git(root, "add", "-A")
        git(root, "commit", "-qm", "x")
        return testing.command_for(project, git(root, "rev-parse", "HEAD").stdout.strip(), {})

    assert guess({"README.md": "hi"}) is None
    assert guess({"package.json": '{"scripts": {"test": "echo \\"Error: no test specified\\" && exit 1"}}'}) is None
    assert guess({"package.json": '{"scripts": {"test": "jest"}}'}) == "npm test"
    assert guess({"yarn.lock": ""}) == "yarn test"
    assert testing.command_for(project, "HEAD", {"test_command": "make check"}) == "make check"
    git(root, "rm", "-q", "package.json", "yarn.lock")
    assert guess({"go.mod": "module x"}) == "go test ./..."
    git(root, "rm", "-q", "go.mod")
    assert guess({"Cargo.toml": "[package]"}) == "cargo test"
    git(root, "rm", "-q", "Cargo.toml")
    monkeypatch.setattr(testing, "_has_xdist", lambda python: False)
    assert guess({"conftest.py": ""}).endswith('" -m pytest -q')
    monkeypatch.setattr(testing, "_has_xdist", lambda python: True)  # pytest-xdist installed: every core
    assert guess({"conftest.py": "# again"}).endswith('" -m pytest -q -n auto')
    venv = root / ".venv" / ("Scripts" if os.name == "nt" else "bin")
    venv.mkdir(parents=True)
    (venv / ("python.exe" if os.name == "nt" else "python")).write_text("")
    assert str(venv) in testing.command_for(project, "HEAD", {})  # the project's own Python


def test_has_xdist_is_false_when_xdist_is_not_installed(monkeypatch):
    import importlib.util
    import sys

    from ownit import testing

    def missing(name):
        raise ModuleNotFoundError(f"No module named '{name.split('.')[0]}'")  # what find_spec does without the parent

    monkeypatch.setattr(importlib.util, "find_spec", missing)
    assert testing._has_xdist(sys.executable) is False


def test_acceptance_section_is_read():
    assert impact.acceptance("x\n\n## Acceptance\n\n**Not met:** old notes crash.\n\n## Notes\n- a.py:1: x") == {
        "verdict": "not met", "text": "**Not met:** old notes crash."}
    assert impact.acceptance("## Acceptance\nMet. Stores normalized tags.")["verdict"] == "met"
    assert impact.acceptance("no section") is None


def test_progress_flags_skipped_steps(repo):  # noqa: F811
    code_step(repo, 0)
    shutil_copy = __import__("shutil").copytree
    shutil_copy(Path(__file__).resolve().parents[1] / "fixtures" / "steps" / "2", work(repo), dirs_exist_ok=True)
    run("commit", "2", "-m", "step 2 before 1", "--feature", "tags")
    assert run("status", "--feature", "tags")["progress"]["skipped"] == [1]
