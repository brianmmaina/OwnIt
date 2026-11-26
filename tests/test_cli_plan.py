"""`explain plan check` (docs/CONTRACT.md section 4)."""

import json
import shutil
from pathlib import Path

import pytest

from explain.cli import main
from helpers import git, init_repo

FIXTURE_PLAN = Path(__file__).resolve().parents[1] / "fixtures" / "plan.md"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A repo on explain-work/tags with the fixture plan at its root; cwd is the repo."""
    path = init_repo(tmp_path / "repo")
    git(path, "commit", "-q", "--allow-empty", "-m", "base")
    git(path, "checkout", "-q", "-b", "explain-work/tags")
    shutil.copy(FIXTURE_PLAN, path / "plan.md")
    monkeypatch.chdir(path)
    return path


def run(capsys, *argv):
    code = main(list(argv))
    return code, json.loads(capsys.readouterr().out)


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
    assert not (repo / ".git" / "explain").exists()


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
