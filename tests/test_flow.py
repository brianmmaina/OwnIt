"""The review loop end to end through the CLI, on the fixtures notes app (docs/FLOW.md cards 4-8)."""

import io
import json
import shutil
from pathlib import Path

import pytest

from explain import scoping, state
from explain.cli import main
from explain.gitops import GitRepo
from helpers import git, init_repo

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PLAN = (FIXTURES / "plan.md").read_text(encoding="utf-8")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """The notes app on main, feature `tags` started and seeded; cwd is the main checkout."""
    path = init_repo(tmp_path / "repo")
    shutil.copytree(FIXTURES / "notes-app", path, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "notes app")
    (path / ".explain").mkdir()
    (path / ".explain" / "config.json").write_text(json.dumps({"integration_branch": "main", "max_unverified": 2}))
    monkeypatch.chdir(path)
    assert run("start", "tags")["ok"]
    scoping.seed(state.shared_dir(GitRepo(str(path)), "tags"), PLAN)
    return path


def run(*argv, stdin: str | None = None, monkeypatch=None):
    import contextlib
    import sys

    out = io.StringIO()
    old_stdin = sys.stdin
    if stdin is not None:
        sys.stdin = io.StringIO(stdin)
    try:
        with contextlib.redirect_stdout(out):
            code = main([*argv, "--json"])
    finally:
        sys.stdin = old_stdin
    result = json.loads(out.getvalue())
    assert (code == 0) == result["ok"], result
    return result


def work(repo) -> Path:
    return Path(state.shared_dir(GitRepo(str(repo)), "tags")) / state.WORKTREE_DIR


def code_step(repo, n: int, **kw):
    """Write fixture step n into A's worktree and commit it through the core."""
    shutil.copytree(FIXTURES / "steps" / str(n), work(repo), dirs_exist_ok=True)
    extra = ["--resolves", kw["resolves"]] if "resolves" in kw else []
    return run("commit", str(n), "-m", f"step {n}", "--feature", "tags", *extra)


def refs(repo):
    return state.refs(GitRepo(str(repo)), "tags")


def test_start_creates_b_a_and_the_worktree(repo):
    r = refs(repo)
    assert r["a"] == r["b"] == git(repo, "rev-parse", "main").stdout.strip()
    assert git(work(repo), "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "explain-work/tags"
    assert run("start", "tags")["code"] == 2  # already started


def test_the_loop(repo):
    # The coder starts at step #0 and may get two commits ahead of B.
    assert run("next", "--wait", "0", "--feature", "tags")["step"]["number"] == 0
    c0 = code_step(repo, 0)["commit"]
    c1 = code_step(repo, 1)["commit"]
    assert code_step(repo, 2)["code"] == 3  # window full
    git(work(repo), "checkout", "-q", "--", ".")
    git(work(repo), "clean", "-qfd")
    assert run("next", "--wait", "0", "--feature", "tags")["action"] == "waiting"

    # Explanations come in; reviews go in order.
    assert run("explanation", c0, "--feature", "tags", stdin="Adds a tags field.")["ok"]
    assert run("verdict", c1, "approve", "--feature", "tags")["code"] == 3
    assert run("verdict", c0, "approve", "--feature", "tags")["b"] == c0
    c2 = code_step(repo, 2)["commit"]

    # Patch #1: B stays; the coder is asked for the fix first.
    patched = run("verdict", c1, "patch", "--note", "split --tag on commas", "--feature", "tags")
    assert patched["entry"] == "S1" and patched["b"] == c0
    nxt = run("next", "--wait", "0", "--feature", "tags")
    assert nxt["action"] == "fix" and nxt["entry"]["id"] == "S1"
    assert run("verdict", c2, "approve", "--feature", "tags")["b"] == c0  # blocked behind the patch

    # The window is full (#1, #2), but a fix is always accepted.
    cli = work(repo) / "notes" / "cli.py"
    cli.write_text(cli.read_text().replace("args.tag.split()", 'args.tag.split(",")'))
    fix = run("commit", "1", "-m", "split --tag on commas", "--resolves", "S1", "--feature", "tags")["commit"]
    assert run("verdict", fix, "approve", "--feature", "tags")["b"] == fix  # B jumps over #1, #2, the fix
    assert scoping.read(state.shared_dir(GitRepo(str(repo)), "tags"))["resolved"][0]["id"] == "S1"

    # Reject #3: A goes back to its parent, the coder redoes the step.
    assert run("next", "--wait", "0", "--feature", "tags")["step"]["number"] == 3
    c3 = code_step(repo, 3)["commit"]
    rejected = run("verdict", c3, "reject", "--note", "use query.with_tag", "--feature", "tags")
    assert rejected["entry"] == "S2" and refs(repo)["a"] == fix
    assert not (Path(state.shared_dir(GitRepo(str(repo)), "tags")) / "commits" / f"{c3}.md").exists()
    nxt = run("next", "--wait", "0", "--feature", "tags")
    assert nxt["action"] == "fix" and nxt["entry"]["kind"] == "reject" and nxt["entry"]["step"] == 3
    redo = code_step(repo, 3, resolves="S2")["commit"]
    assert run("verdict", redo, "approve", "--feature", "tags")["b"] == redo

    status = run("status", "--feature", "tags")
    assert status["pending"] == [] and status["open"] == []
    assert status["window"] == {"unreviewed": 0, "max": 2}


def test_fix_of_a_fix_clears_both(repo):
    c0 = code_step(repo, 0)["commit"]
    run("verdict", c0, "patch", "--note", "first", "--feature", "tags")  # S1
    (work(repo) / "a.txt").write_text("a\n")
    fix1 = run("commit", "0", "-m", "fix", "--resolves", "S1", "--feature", "tags")["commit"]
    run("verdict", fix1, "patch", "--note", "again", "--feature", "tags")  # S2
    (work(repo) / "b.txt").write_text("b\n")
    fix2 = run("commit", "0", "-m", "fix again", "--resolves", "S2", "--feature", "tags")["commit"]
    assert run("verdict", fix2, "approve", "--feature", "tags")["b"] == fix2
    assert run("status", "--feature", "tags")["open"] == []


def test_verdict_needs_a_note_and_a_pending_commit(repo):
    c0 = code_step(repo, 0)["commit"]
    assert run("verdict", c0, "patch", "--feature", "tags")["code"] == 2
    assert run("verdict", "main", "approve", "--feature", "tags")["code"] == 3


def test_commit_refuses_an_unknown_step_and_an_empty_tree(repo):
    assert run("commit", "9", "-m", "x", "--feature", "tags")["code"] == 2
    assert run("commit", "0", "-m", "x", "--feature", "tags")["code"] == 2  # nothing changed


def test_feature_comes_from_the_branch(repo, monkeypatch):
    monkeypatch.chdir(work(repo))
    assert run("status")["feature"] == "tags"


def test_attest_stamps_b_and_pushes(repo, tmp_path, monkeypatch):
    from explain import attest

    monkeypatch.setattr(attest.shutil, "which", lambda name: None)  # no gh: never touch GitHub in tests
    bare = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", str(bare))
    git(repo, "remote", "add", "origin", str(bare))

    c0 = code_step(repo, 0)["commit"]
    assert run("attest", "--interview", "passed", "--summary", "ok", "--feature", "tags")["code"] == 3  # unreviewed
    run("verdict", c0, "patch", "--note", "more tests", "--feature", "tags")
    assert run("attest", "--interview", "passed", "--summary", "ok", "--feature", "tags")["code"] == 3  # S1 open
    (work(repo) / "t.txt").write_text("t\n")
    fix = run("commit", "0", "-m", "more tests", "--resolves", "S1", "--feature", "tags")["commit"]
    run("verdict", fix, "approve", "--feature", "tags")
    assert run("attest", "--interview", "failed", "--summary", "x", "--feature", "tags")["code"] == 2

    result = run("attest", "--interview", "passed", "--summary", "Explained the tag model.", "--feature", "tags")
    stamp = result["commit"]
    assert result["pushed"] and result["pr"] is None and "Explain-Interview: passed" in result["body"]
    assert git(repo, "rev-parse", f"{stamp}^{{tree}}").stdout == git(repo, "rev-parse", f"{fix}^{{tree}}").stdout
    message = git(repo, "log", "-1", "--format=%B", stamp).stdout
    assert message.startswith("Attest: Tags for notes")
    assert "Explain-Commits: 2 reviewed (1 patched, 0 rejected and redone)" in message
    note = git(repo, "notes", "--ref=refs/notes/explain", "show", stamp).stdout
    assert c0[:7] in note and fix[:7] in note and "Explained the tag model." in note
    assert git(bare, "rev-parse", "refs/heads/explain/tags").stdout.strip() == stamp
    assert git(bare, "rev-parse", "--verify", "refs/notes/explain").returncode == 0


def test_attest_without_a_remote_stays_local(repo):
    c0 = code_step(repo, 0)["commit"]
    run("verdict", c0, "approve", "--feature", "tags")
    result = run("attest", "--interview", "passed", "--summary", "ok", "--feature", "tags")
    assert result["pushed"] is False and "not pushed" in result["messages"][0]


def test_seed_from_a_plan_file(tmp_path, monkeypatch):
    path = init_repo(tmp_path / "repo")
    git(path, "commit", "-q", "--allow-empty", "-m", "base")
    (path / ".explain").mkdir()
    (path / ".explain" / "config.json").write_text('{"integration_branch": "main"}')
    monkeypatch.chdir(path)
    run("start", "tags")
    assert run("seed", "--feature", "tags")["code"] == 2  # grill-me has not written plan.md yet
    result = run("seed", "--feature", "tags", "--plan", str(FIXTURES / "plan.md"))
    assert result["plan_rev"].startswith("sha256:")
    assert run("next", "--wait", "0", "--feature", "tags")["step"]["number"] == 0
    assert run("seed", "--feature", "tags", "--plan", str(FIXTURES / "plan.md"))["code"] == 2  # once only


def test_commit_leaves_claude_local_settings_out(repo):
    # Claude Code writes the coder's own permission choices here; they must never land in a commit.
    local = work(repo) / ".claude" / "settings.local.json"
    local.parent.mkdir(exist_ok=True)
    local.write_text('{"permissions": {"allow": ["Bash(cd:*)"]}}')
    sha = code_step(repo, 0)["commit"]
    files = git(work(repo), "show", "--name-only", "--format=", sha).stdout.split()
    assert ".claude/settings.local.json" not in files
    assert local.exists()  # left alone on disk
