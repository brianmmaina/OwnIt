"""The Start flow and Gate 2: profile choice, spec and plan handed over by grill-me,
seeding scoping.md with both, and the list of features to continue (docs/FLOW.md cards 1-3)."""

import json
from pathlib import Path

import pytest
from test_flow import run

from explain import scoping, state
from explain.gitops import GitRepo
from helpers import git, init_repo

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PLAN = (FIXTURES / "plan.md").read_text(encoding="utf-8")
SPEC = """The engineer's picture: a CLI notes app; model.py holds Note, store.py saves JSON, cli.py parses args.
Goal: let users tag notes and list them by tag.
"""


@pytest.fixture
def repo(tmp_path, monkeypatch):
    path = init_repo(tmp_path / "repo")
    git(path, "commit", "-q", "--allow-empty", "-m", "base")
    (path / ".explain").mkdir()
    (path / ".explain" / "config.json").write_text(json.dumps({"integration_branch": "main"}))
    monkeypatch.chdir(path)
    return path


def shared(repo, feature="tags") -> Path:
    return Path(state.shared_dir(GitRepo(str(repo)), feature))


# --- profile --------------------------------------------------------------------


def test_profile_is_unchosen_until_set(repo):
    before = run("profile")
    assert before["configured"] is False
    assert {c["id"] for c in before["choices"]} == {"software-general", "domain-science"}
    after = run("profile", "--set", "domain-science")
    assert after["configured"] is True and after["id"] == "domain-science"
    assert (repo / ".explain" / "profile.md").is_file()
    assert run("profile")["id"] == "domain-science"


def test_unknown_profile_is_refused(repo):
    assert run("profile", "--set", "astrology")["ok"] is False


# --- spec and plan before the gate ------------------------------------------------


def test_plan_save_validates_and_show_reads_it_back(repo):
    run("start", "tags")
    assert run("plan", "show", "--feature", "tags")["plan"] is None
    assert run("plan", "save", "--feature", "tags", stdin="# Plan: x\n\n## #1 wrong start\n- intent: y\n")["ok"] is False
    assert not (shared(repo) / "plan.md").exists()  # an invalid plan is never written
    saved = run("plan", "save", "--feature", "tags", stdin=PLAN)
    assert saved["steps"] >= 1 and saved["plan_rev"].startswith("sha256:")
    shown = run("plan", "show", "--feature", "tags")
    assert shown["plan"]["title"] == "Tags for notes" and shown["plan"]["steps"][0]["number"] == 0


def test_seed_carries_the_spec_and_the_plan(repo):
    run("start", "tags")
    run("spec", "--feature", "tags", stdin=SPEC)
    run("plan", "save", "--feature", "tags", stdin=PLAN)
    result = run("seed", "--feature", "tags")
    assert result["spec"] is True
    doc = scoping.read(str(shared(repo)))
    assert doc["spec"].strip() == SPEC.strip()
    assert doc["plan"].strip() == PLAN.strip()
    text = (shared(repo) / "scoping.md").read_text(encoding="utf-8")
    assert text.index("## Spec") < text.index("## Plan") < text.index("## Open")


def test_plan_and_spec_are_fixed_after_the_gate(repo):
    run("start", "tags")
    run("plan", "save", "--feature", "tags", stdin=PLAN)
    run("seed", "--feature", "tags")
    assert run("plan", "save", "--feature", "tags", stdin=PLAN)["code"] == 2
    assert run("spec", "--feature", "tags", stdin=SPEC)["code"] == 2


def test_spec_cannot_fake_a_section(repo):
    run("start", "tags")
    assert run("spec", "--feature", "tags", stdin="fine\n## Open\nsneaky\n")["ok"] is False


# --- scoping.md with and without a spec --------------------------------------------


def test_scoping_round_trip_with_a_spec(tmp_path):
    scoping.seed(str(tmp_path), PLAN, SPEC)
    scoping.add_entry(str(tmp_path), "steer", "keep it small", "me@x")
    doc = scoping.read(str(tmp_path))
    assert scoping.parse(scoping.render(doc)) == doc
    assert doc["spec"].strip() == SPEC.strip() and doc["open"][0]["note"] == "keep it small"


def test_scoping_without_a_spec_has_no_spec_section(tmp_path):
    scoping.seed(str(tmp_path), PLAN)
    assert "## Spec" not in (tmp_path / "scoping.md").read_text(encoding="utf-8")
    assert scoping.read(str(tmp_path))["spec"] == ""


# --- features to continue ---------------------------------------------------------


def test_features_lists_each_with_its_stage(repo):
    assert run("features")["features"] == []
    run("start", "tags")
    run("start", "search")
    run("plan", "save", "--feature", "search", stdin=PLAN)
    run("seed", "--feature", "tags", "--plan", str(FIXTURES / "plan.md"))
    found = {f["name"]: f for f in run("features")["features"]}
    assert found["tags"]["stage"] == "coding" and found["tags"]["title"] == "Tags for notes"
    assert found["search"]["stage"] == "planning" and found["search"]["title"] == "Tags for notes"


# --- settings and the target-branch fallback -----------------------------------------


def test_target_falls_back_to_a_local_main_without_config_or_origin(tmp_path, monkeypatch):
    path = init_repo(tmp_path / "bare")
    git(path, "commit", "-q", "--allow-empty", "-m", "base")
    monkeypatch.chdir(path)
    assert run("config")["target"] == {"name": "main", "source": "local main"}
    assert run("start", "tags")["target"] == "main"


def test_target_falls_back_to_the_current_branch(tmp_path, monkeypatch):
    path = init_repo(tmp_path / "dev", branch="develop")
    git(path, "commit", "-q", "--allow-empty", "-m", "base")
    monkeypatch.chdir(path)
    assert run("config")["target"]["name"] == "develop"


def test_config_set_and_validation(repo):
    result = run("config", "--set", "max_unverified=3", "--set", "integration_branch=main")
    assert result["settings"] == {"integration_branch": "main", "max_unverified": 3, "require_quiz": True,
                                  "test_command": None, "test_timeout": 300, "quiz_questions": 5,
                                  "ponytail": "full"}
    assert result["initialized"] is False  # no hook in .claude/settings.json yet
    assert "main" in result["branches"]
    assert run("config", "--set", "max_unverified=0")["code"] == 2
    assert run("config", "--set", "integration_branch=explain/x")["code"] == 2
    assert run("config", "--set", "colour=blue")["code"] == 2
    assert run("config", "--set", "require_quiz=maybe")["code"] == 2
    assert run("config", "--set", "test_timeout=5")["code"] == 2
    changed = run("config", "--set", "require_quiz=false", "--set", "test_command=make test")["settings"]
    assert changed["require_quiz"] is False and changed["test_command"] == "make test"
    assert run("config", "--set", "integration_branch=")["settings"]["integration_branch"] is None
    # ponytail setting
    assert run("config", "--set", "ponytail=lite")["settings"]["ponytail"] == "lite"
    assert run("config", "--set", "ponytail=off")["settings"]["ponytail"] == "off"
    assert run("config", "--set", "ponytail=aggressive")["code"] == 2


def test_init_commit_works_when_claude_dir_is_gitignored(tmp_path, monkeypatch):
    path = init_repo(tmp_path / "ignored")
    (path / ".gitignore").write_text(".claude\n.explain/\n")
    git(path, "add", ".gitignore")
    git(path, "commit", "-q", "-m", "base")
    monkeypatch.chdir(path)
    result = run("init", "--commit")
    assert result["committed"]
    tracked = git(path, "ls-files").stdout.split()
    assert ".claude/settings.json" in tracked and ".claude/skills/explain-grill-me/SKILL.md" in tracked
    assert ".claude/skills/ponytail/SKILL.md" in tracked
    assert ".claude/skills/explain-review/docs/how-explain-works.md" in tracked
    assert ".explain/config.json" in tracked
    assert run("start", "tags")["ok"]
    assert run("init", "--commit")["committed"] is None  # nothing new the second time
