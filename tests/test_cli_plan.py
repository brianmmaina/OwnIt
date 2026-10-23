"""`explain plan check` and `explain plan rev` (docs/CONTRACT.md section 4)."""

import json
import shutil
from pathlib import Path

import pytest

from explain import gitops, ledger
from explain.cli import main
from helpers import git, init_repo

FIXTURE_PLAN = Path(__file__).resolve().parents[1] / "fixtures" / "plan.md"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A repo on explain/work/tags with the fixture plan at its root; cwd is the repo."""
    path = init_repo(tmp_path / "repo")
    git(path, "commit", "-q", "--allow-empty", "-m", "base")
    git(path, "checkout", "-q", "-b", "explain/work/tags")
    shutil.copy(FIXTURE_PLAN, path / "plan.md")
    monkeypatch.chdir(path)
    return path


def run(capsys, *argv):
    code = main(list(argv))
    return code, json.loads(capsys.readouterr().out)


def plan_events(repo):
    common = gitops.git_common_dir(gitops.GitRepo(str(repo)))
    return [e for e in ledger.read(common) if e["type"] == "plan_revised"]


# --- plan check ----------------------------------------------------------------


def test_check_valid_plan(repo, capsys):
    """FR-2, NFR-3: a valid plan exits 0 with the contract's JSON."""
    code, out = run(capsys, "plan", "check", "--json")
    assert code == 0 and out["ok"] is True
    assert [s["number"] for s in out["steps"]] == [0, 1, 2, 3, 4, 5]
    assert out["plan_rev"].startswith("sha256:")
    assert set(out["steps"][0]) == {"number", "title", "intent", "touches", "acceptance", "depends_on", "risk"}


@pytest.mark.parametrize("argv", [
    ["plan", "check", "--json"],
    ["plan", "check", "plan.md", "--json"],  # the exact call grill-me makes
    ["--json", "plan", "check"],
])
def test_json_flag_works_before_or_after_the_subcommand(repo, capsys, argv):
    """NFR-3: every command takes --json, wherever it is placed."""
    code, out = run(capsys, *argv)
    assert code == 0 and out["ok"] is True


def test_check_writes_nothing(repo, capsys):
    run(capsys, "plan", "check", "--json")
    assert plan_events(repo) == []


def test_check_invalid_plan(repo, capsys):
    """FR-2: an invalid plan exits 2 with {"ok": false, ...} on stdout."""
    (repo / "plan.md").write_text("## #0 Only\n- touches: a.py\n")
    code, out = run(capsys, "plan", "check", "--json")
    assert code == 2
    assert out == {"ok": False, "code": 2, "error": out["error"]}
    assert "missing intent" in out["error"]


def test_check_missing_file(repo, capsys):
    code, out = run(capsys, "plan", "check", "nope.md", "--json")
    assert code == 2 and out["ok"] is False
    assert "no plan at" in out["error"]


def test_explicit_path_is_relative_to_the_current_folder(repo, capsys, monkeypatch):
    (repo / "docs").mkdir()
    shutil.copy(FIXTURE_PLAN, repo / "docs" / "other.md")
    monkeypatch.chdir(repo / "docs")
    code, out = run(capsys, "plan", "check", "other.md", "--json")
    assert code == 0 and len(out["steps"]) == 6


def test_default_plan_is_found_from_a_subfolder(repo, capsys, monkeypatch):
    (repo / "src").mkdir()
    monkeypatch.chdir(repo / "src")
    code, out = run(capsys, "plan", "check", "--json")
    assert code == 0 and len(out["steps"]) == 6


# --- plan rev ------------------------------------------------------------------


def test_rev_records_once(repo, capsys):
    """FR-2: plan rev appends plan_revised only when the revision changed."""
    _, first = run(capsys, "plan", "rev", "--json")
    _, second = run(capsys, "plan", "rev", "--json")
    assert first["recorded"] is True and first["previous"] is None
    assert second["recorded"] is False and second["previous"] == first["plan_rev"]
    events = plan_events(repo)
    assert len(events) == 1
    assert events[0]["session"] == "tags" and events[0]["steps"] == [0, 1, 2, 3, 4, 5]


def test_rev_records_an_edit(repo, capsys):
    _, first = run(capsys, "plan", "rev", "--json")
    with open(repo / "plan.md", "a", encoding="utf-8") as fh:
        fh.write("\n")
    _, second = run(capsys, "plan", "rev", "--json")
    assert second["recorded"] is True and second["previous"] == first["plan_rev"]
    assert len(plan_events(repo)) == 2


def test_rev_compares_within_its_own_session(repo, capsys):
    """Another session's revision is not this session's `previous`."""
    _, first = run(capsys, "plan", "rev", "--json")
    git(repo, "checkout", "-q", "-b", "explain/work/other")
    _, other = run(capsys, "plan", "rev", "--json")
    assert other["recorded"] is True and other["previous"] is None
    assert [e["session"] for e in plan_events(repo)] == ["tags", "other"]


def test_rev_invalid_plan_records_nothing(repo, capsys):
    (repo / "plan.md").write_text("no steps here\n")
    code, out = run(capsys, "plan", "rev", "--json")
    assert code == 2 and out["ok"] is False
    assert plan_events(repo) == []
