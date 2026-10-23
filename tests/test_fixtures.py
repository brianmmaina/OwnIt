"""The fixture repo builds, its own tests pass, and every seeded problem in
fixtures/README.md is really there."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from explain.signals import grade, intensity_hints

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("fixture_build", ROOT / "fixtures" / "build.py")
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    dest = tmp_path_factory.mktemp("fixture") / "notes"
    commits = build.build(str(dest))
    return dest, commits


def git(dest, *args):
    return subprocess.run(["git", *args], cwd=dest, capture_output=True, text=True, check=True).stdout


def notes(dest, tmp_path, *args):
    """Run the fixture app's CLI in the built repo; return the stored notes."""
    store = tmp_path / "notes.json"
    subprocess.run([sys.executable, "-m", "notes.cli", "--file", str(store), *args], cwd=dest, check=True,
                   capture_output=True, text=True)
    return json.loads(store.read_text())["notes"]


def test_six_steps_each_with_its_trailer(repo):
    dest, commits = repo
    assert len(commits) == 7
    trailers = git(dest, "log", "--reverse", "--format=%(trailers:key=Explain-Step,valueonly)", "main..HEAD")
    assert [t for t in trailers.split() if t] == [f"#{n}" for n in range(6)]


def test_build_is_deterministic(repo, tmp_path):
    _, commits = repo
    assert build.build(str(tmp_path / "again")) == commits


def test_plan_titles_match_the_steps(repo):
    dest, _ = repo
    subjects = git(dest, "log", "--reverse", "--format=%s", "main..HEAD").splitlines()
    assert subjects == [build.step_titles()[n] for n in range(6)]


@pytest.mark.parametrize("ref", ["main", "HEAD"])
def test_app_tests_pass_at_base_and_with_every_seed(repo, ref):
    dest, _ = repo
    git(dest, "checkout", "-q", ref)
    try:
        proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=dest,
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc.stdout + proc.stderr
    finally:
        git(dest, "checkout", "-q", build.WORK_BRANCH)


def test_seeded_bug_comma_separated_tags_are_one_tag(repo, tmp_path):
    dest, _ = repo
    assert notes(dest, tmp_path, "add", "x", "--tag", "a,b")[0]["tags"] == ["a,b"]


def test_seeded_wrong_design_list_matches_note_text(repo, tmp_path):
    dest, _ = repo
    notes(dest, tmp_path, "add", "finish homework")
    out = subprocess.run([sys.executable, "-m", "notes.cli", "--file", str(tmp_path / "notes.json"), "list", "--tag",
                          "work"], cwd=dest, check=True, capture_output=True, text=True).stdout
    assert "finish homework" in out


def test_seeded_out_of_plan_edit_in_step_5(repo):
    dest, commits = repo
    changed = git(dest, "show", "--name-only", "--format=", commits[6]).split()
    assert sorted(changed) == ["README.md", "notes/store.py"]
    assert "touches: README.md\n" in (dest / "plan.md").read_text()


def test_batch_3_is_high_grade(repo):
    dest, commits = repo
    base, head = commits[4], commits[6]
    numstat = git(dest, "diff", "--numstat", base, head)
    diff = git(dest, "diff", base, head)
    assert "schemas-migrations" in intensity_hints(numstat, diff, [])["tier2_triggers"]


@pytest.mark.parametrize("base, head, expected", [
    (0, 2, "normal"),  # B1: #0, #1
    (2, 4, "normal"),  # B2: #2, #3
    (4, 6, "high"),    # B3: #4 adds notes/migrations/
    (5, 6, "normal"),  # #5 alone: the README step is not low, because of the out-of-plan store.py edit
])
def test_fixture_batch_grades(repo, base, head, expected):
    """FR-6: the grades the S2 window rule sees for the fixture's batches."""
    dest, commits = repo
    numstat = git(dest, "diff", "--numstat", commits[base], commits[head])
    diff = git(dest, "diff", commits[base], commits[head])
    assert grade(intensity_hints(numstat, diff, [])) == expected
