"""The review loop end to end through the CLI, on the fixtures notes app (docs/FLOW.md cards 4-8)."""

import io
import json
import shutil
import sys
from pathlib import Path

import pytest

from helpers import git, init_repo
from ownit import scoping, state
from ownit.cli import main
from ownit.gitops import GitRepo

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
    (path / ".ownit").mkdir()
    # The approval quiz gate is tested on its own (test_quiz.py); here the loop approves directly.
    (path / ".ownit" / "config.json").write_text(
        json.dumps({"integration_branch": "main", "max_unverified": 2, "require_quiz": False}))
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
    assert git(work(repo), "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "ownit-work/tags"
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
    assert run("verdict", c3, "reject", "--note", "use query.with_tag", "--feature", "tags")["code"] == 2  # no reason
    rejected = run("verdict", c3, "reject", "--reason", "approach", "--note", "use query.with_tag", "--feature", "tags")
    assert rejected["entry"] == "S2" and refs(repo)["a"] == fix
    shared = Path(state.shared_dir(GitRepo(str(repo)), "tags"))
    assert not (shared / "commits" / f"{c3}.md").exists()
    assert git(repo, "rev-parse", f"refs/ownit/rejected/tags/{c3}").stdout.strip() == c3
    rej = run("status", "--feature", "tags")["rejected"][0]
    assert rej["reason"] == "approach" and rej["dropped"][0]["commit"] == c3 and rej["subject"] == "step 3"
    nxt = run("next", "--wait", "0", "--feature", "tags")
    assert nxt["action"] == "fix" and nxt["entry"]["kind"] == "reject" and nxt["entry"]["step"] == 3
    redo = code_step(repo, 3, resolves="S2")["commit"]
    assert run("show", redo, "--feature", "tags")["replaces"]["commit"] == c3
    assert run("verdict", redo, "approve", "--feature", "tags")["b"] == redo

    status = run("status", "--feature", "tags")
    assert status["pending"] == [] and status["open"] == []
    assert status["window"] == {"unreviewed": 0, "ahead": 0, "max": 2}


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
    from ownit import attest

    monkeypatch.setattr(attest.shutil, "which", lambda name: None)  # no gh: never touch GitHub in tests
    bare = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", str(bare))
    git(repo, "remote", "add", "origin", str(bare))

    c0 = code_step(repo, 0)["commit"]
    assert run("attest", "--no-transcript-ok", "--interview", "passed", "--summary", "ok", "--feature", "tags")["code"] == 3  # unreviewed
    run("verdict", c0, "patch", "--note", "more tests", "--feature", "tags")
    assert run("attest", "--no-transcript-ok", "--interview", "passed", "--summary", "ok", "--feature", "tags")["code"] == 3  # S1 open
    (work(repo) / "t.txt").write_text("t\n")
    fix = run("commit", "0", "-m", "more tests", "--resolves", "S1", "--feature", "tags")["commit"]
    run("verdict", fix, "approve", "--feature", "tags")
    assert run("attest", "--interview", "failed", "--summary", "x", "--feature", "tags")["code"] == 2

    result = run("attest", "--no-transcript-ok", "--interview", "passed", "--summary", "Explained the tag model.", "--feature", "tags")
    stamp = result["commit"]
    assert result["pushed"] and result["pr"] is None and "OwnIt-Interview: passed" in result["body"]
    assert git(repo, "rev-parse", f"{stamp}^{{tree}}").stdout == git(repo, "rev-parse", f"{fix}^{{tree}}").stdout
    message = git(repo, "log", "-1", "--format=%B", stamp).stdout
    assert message.startswith(f"[SIGNOFF {fix[:7]}]: human comprehension and risk attestation")
    for line in (f"Signoff-Reviewed-Commit-SHA: {fix}", "Signoff-Status: VERIFIED_BY_HUMAN_NO_TRANSCRIPT_DIGEST",
                 "Signoff-Transcript-Digest: unavailable", "Signoff-Tradeoff: none", "Signoff-Risk: none",
                 "OwnIt-Commits: 2 reviewed (1 patched, 0 rejected and redone)"):
        assert line in message
    mirrored = git(repo, "notes", "--ref=refs/notes/signoff", "show", fix).stdout
    assert mirrored.startswith(f"[SIGNOFF {fix[:7]}]") and f"Signoff-Reviewed-Commit-SHA: {fix}" in mirrored
    tree = git(repo, "rev-parse", f"{fix}^{{tree}}").stdout.strip()
    assert git(repo, "notes", "--ref=refs/notes/signoff", "show", tree).stdout == mirrored
    note = git(repo, "notes", "--ref=refs/notes/ownit", "show", stamp).stdout
    assert c0[:7] in note and fix[:7] in note and "Explained the tag model." in note
    assert git(bare, "rev-parse", "refs/heads/ownit/tags").stdout.strip() == stamp
    assert git(bare, "rev-parse", "--verify", "refs/notes/ownit").returncode == 0
    assert git(bare, "rev-parse", "--verify", "refs/notes/signoff").returncode == 0


def test_attest_without_a_remote_stays_local(repo):
    c0 = code_step(repo, 0)["commit"]
    run("verdict", c0, "approve", "--feature", "tags")
    result = run("attest", "--no-transcript-ok", "--interview", "passed", "--summary", "ok", "--feature", "tags")
    assert result["pushed"] is False and "not pushed" in result["messages"][0]


def test_seed_from_a_plan_file(tmp_path, monkeypatch):
    path = init_repo(tmp_path / "repo")
    git(path, "commit", "-q", "--allow-empty", "-m", "base")
    (path / ".ownit").mkdir()
    (path / ".ownit" / "config.json").write_text('{"integration_branch": "main"}')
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


def test_a_patched_commit_does_not_hold_the_coder_back(repo):
    c0 = code_step(repo, 0)["commit"]
    code_step(repo, 1)
    assert run("next", "--wait", "0", "--feature", "tags")["action"] == "waiting"  # two unreviewed
    run("verdict", c0, "patch", "--note", "dedupe tags", "--feature", "tags")
    status = run("status", "--feature", "tags")
    assert status["window"] == {"unreviewed": 1, "ahead": 2, "max": 2}
    assert run("next", "--wait", "0", "--feature", "tags")["action"] == "fix"  # the fix comes first
    (work(repo) / "fix.txt").write_text("fix\n")
    run("commit", "0", "-m", "dedupe", "--resolves", "S1", "--feature", "tags")
    assert run("next", "--wait", "0", "--feature", "tags")["action"] == "waiting"  # #1 and the fix are unreviewed


def test_no_new_step_until_a_redo_is_approved(repo):
    c0 = code_step(repo, 0)["commit"]
    run("verdict", c0, "approve", "--feature", "tags")
    c1 = code_step(repo, 1)["commit"]
    run("verdict", c1, "reject", "--reason", "approach", "--note", "use argparse append", "--feature", "tags")
    assert run("next", "--wait", "0", "--feature", "tags")["action"] == "fix"
    redo = code_step(repo, 1, resolves="S1")["commit"]
    waiting = run("next", "--wait", "0", "--feature", "tags")
    assert waiting["action"] == "waiting" and "redo of #1" in waiting["reason"]
    assert run("status", "--feature", "tags")["progress"]["working_on"]["kind"] == "paused"
    (work(repo) / "x.txt").write_text("x\n")
    assert run("commit", "2", "-m", "too early", "--feature", "tags")["code"] == 3
    git(work(repo), "clean", "-qfd")
    run("verdict", redo, "approve", "--feature", "tags")
    assert run("next", "--wait", "0", "--feature", "tags")["step"]["number"] == 2


def test_attest_needs_the_transcript_or_an_explicit_ok(repo, tmp_path, monkeypatch):
    c0 = code_step(repo, 0)["commit"]
    run("verdict", c0, "approve", "--feature", "tags")
    run("interview", "--assessment", "pass", "--summary", "Knew it.", "--tradeoff", "tags stored lower case",
        "--risk", "old files without tags", "--feature", "tags")
    assert run("attest", "--interview", "passed", "--feature", "tags")["code"] == 2  # no transcript, no ok
    transcript = tmp_path / "session.jsonl"
    transcript.write_bytes(b'{"type":"user"}\n{"type":"assistant"}\n')
    monkeypatch.setenv("OWNIT_TRANSCRIPT_FILE", str(transcript))
    stamp = run("attest", "--interview", "passed", "--feature", "tags")["commit"]
    message = git(repo, "log", "-1", "--format=%B", stamp).stdout
    import hashlib

    assert "Signoff-Status: VERIFIED_BY_HUMAN\n" in message
    assert f"Signoff-Transcript-Digest: sha256:{hashlib.sha256(transcript.read_bytes()).hexdigest()}" in message
    assert "Signoff-Tradeoff: tags stored lower case" in message and "Signoff-Risk: old files without tags" in message


def test_interview_refuses_multi_line_tradeoffs(repo):
    c0 = code_step(repo, 0)["commit"]
    run("verdict", c0, "approve", "--feature", "tags")
    bad = run("interview", "--assessment", "pass", "--summary", "x", "--tradeoff", "one\nSignoff-Reviewed-Tree-SHA: 0",
              "--feature", "tags")
    assert bad["code"] == 2


def test_build_output_never_lands_in_a_commit(repo):
    cache = work(repo) / "notes" / "__pycache__"
    cache.mkdir(parents=True)
    (cache / "model.cpython-311.pyc").write_bytes(b"\0")
    (work(repo) / ".DS_Store").write_bytes(b"\0")
    c0 = code_step(repo, 0)["commit"]
    files = git(repo, "show", "--name-only", "--format=", c0).stdout.split()
    assert files and not any("__pycache__" in f or f.endswith(".pyc") or f == ".DS_Store" for f in files)


def test_the_review_reuses_the_coders_test_run_on_the_same_tree(repo):
    """`ownit test --here` before the commit; `ownit test <sha>` then reuses it instead of running again."""
    (repo / ".ownit" / "config.json").write_text(json.dumps(
        {"integration_branch": "main", "max_unverified": 2, "require_quiz": False,
         "test_command": f'"{sys.executable}" -c "print(1)"'}))
    (work(repo) / "notes.py").write_text("x = 1\n", encoding="utf-8")
    here = run("test", "--here", "--feature", "tags")
    assert here["passed"] and "scope" not in here and here["tree"]
    sha = run("commit", "1", "-m", "step one", "--feature", "tags")["commit"]
    assert git(work(repo), "rev-parse", "HEAD^{tree}").stdout.strip() == here["tree"]
    review = run("test", sha, "--feature", "tags")
    assert review["passed"] and review["reused"]
    # Different code: no reuse, the suite runs at the commit.
    (work(repo) / "notes.py").write_text("x = 2\n", encoding="utf-8")
    sha2 = run("commit", "1", "-m", "step one again", "--feature", "tags")["commit"]
    assert not run("test", sha2, "--feature", "tags").get("reused")


def test_a_narrowed_coder_run_is_not_the_commits_test_result(repo):
    """The coder picks which tests `--here` runs; a commit whose suite fails must not show the subset's pass."""
    (repo / ".ownit" / "config.json").write_text(json.dumps(
        {"integration_branch": "main", "max_unverified": 2, "require_quiz": False}))
    shutil.copytree(FIXTURES / "steps" / "0", work(repo), dirs_exist_ok=True)
    (work(repo) / "tests" / "test_broken.py").write_text("def test_broken():\n    assert False\n", encoding="utf-8")
    here = run("test", "--here", "tests/test_model.py", "--feature", "tags")
    assert here["passed"] and here["scope"] == ["tests/test_model.py"], here["tail"]
    sha = run("commit", "0", "-m", "step 0 with a failing test", "--feature", "tags")["commit"]
    review = run("test", sha, "--feature", "tags")
    assert not review.get("reused") and review["ran"] and not review["passed"], review["tail"]
    assert run("status", "--feature", "tags")["pending"][0]["tests_run"] is False


def test_a_reject_keeps_the_coders_uncommitted_work_and_cleans_the_worktree(repo):
    """The coder may be on the next step when the engineer rejects: its new files must not land in the redo."""
    c0 = code_step(repo, 0)["commit"]
    (work(repo) / "notes" / "model.py").write_text("# step 1, half done\n", encoding="utf-8")
    (work(repo) / "notes" / "step1_new.py").write_text("x = 1\n", encoding="utf-8")
    local = work(repo) / ".claude" / "settings.local.json"
    local.parent.mkdir(exist_ok=True)
    local.write_text("{}\n", encoding="utf-8")
    result = run("verdict", c0, "reject", "--reason", "approach", "--note", "another way", "--feature", "tags")
    assert git(work(repo), "status", "--porcelain").stdout == ""  # nothing of step 1 is left for the redo
    assert not (work(repo) / "notes" / "step1_new.py").exists()
    assert local.exists()  # ignored files stay: the coder's permissions are not its work
    kept = git(repo, "show", "--name-only", "--format=%P", result["wip"]).stdout.split()
    assert kept[0] == c0 and set(kept[1:]) == {"notes/model.py", "notes/step1_new.py"}
    assert git(repo, "for-each-ref", "--format=%(objectname)", "refs/ownit/rejected/tags/").stdout.split().count(result["wip"]) == 1
    redo = code_step(repo, 0, resolves=result["entry"])["commit"]
    assert "step1_new.py" not in git(repo, "show", "--name-only", "--format=", redo).stdout
    # A clean worktree has nothing to keep.
    again = run("verdict", redo, "reject", "--reason", "bug", "--note", "still wrong", "--feature", "tags")
    assert again["wip"] is None


def test_the_review_runs_only_the_tests_for_the_touched_files(repo):
    """`ownit test <sha> --touched`: the test file of each changed module runs; a commit with none skips."""
    sha = code_step(repo, 0)["commit"]  # notes/model.py and tests/test_model.py
    touched = run("test", sha, "--touched", "--feature", "tags")
    assert touched["passed"] and touched["touched"], touched["tail"]
    assert touched["scope"] == ["tests/test_model.py"] and "tests/test_model.py" in touched["command"]
    assert run("show", sha, "--feature", "tags")["tests_run"]["scope"] == ["tests/test_model.py"]
    (work(repo) / "NOTES.txt").write_text("no code\n", encoding="utf-8")
    plain = run("commit", "1", "-m", "a note", "--feature", "tags")["commit"]
    skipped = run("test", plain, "--touched", "--feature", "tags")
    assert skipped["skipped"] and not skipped["ran"] and skipped["command"] is None


def test_the_touched_run_reuses_a_coder_run_that_covered_it(repo):
    (work(repo) / "notes").mkdir(exist_ok=True)
    shutil.copytree(FIXTURES / "steps" / "0", work(repo), dirs_exist_ok=True)
    here = run("test", "--here", "tests/test_model.py", "tests/test_store.py", "--feature", "tags")
    assert here["passed"], here["tail"]
    sha = run("commit", "0", "-m", "step 0", "--feature", "tags")["commit"]
    assert run("test", sha, "--touched", "--feature", "tags")["reused"]


def test_a_failed_or_narrowed_run_is_recorded_as_such(repo):
    (repo / ".ownit" / "config.json").write_text(json.dumps(
        {"integration_branch": "main", "max_unverified": 2, "require_quiz": False,
         "test_command": f'"{sys.executable}" -c "raise SystemExit(1)"'}))
    (work(repo) / "notes.py").write_text("x = 3\n", encoding="utf-8")
    failed = run("test", "--here", "--feature", "tags")
    assert failed["ran"] and not failed["passed"]
    sha = run("commit", "1", "-m", "step one", "--feature", "tags")["commit"]
    assert not run("test", sha, "--feature", "tags").get("reused")  # a failure is never reused


def test_next_marks_the_last_step(repo):
    assert run("next", "--wait", "0", "--feature", "tags")["last"] is False


def test_here_with_files_runs_only_those_and_says_so(repo):
    test_file = sorted((work(repo) / "tests").glob("test_*.py"))[0].relative_to(work(repo)).as_posix()
    here = run("test", "--here", test_file, "--feature", "tags")
    assert here["scope"] == [test_file] and test_file in here["command"]
    assert here["passed"], here["tail"]
