"""`ownit hook` (PreToolUse) and `ownit init`."""

import io
import json
import shutil
import sys
from pathlib import Path

import pytest

from helpers import git, init_repo
from ownit import install, scoping, state
from ownit.cli import main
from ownit.errors import OwnItError
from ownit.gitops import GitRepo

PLAN = (Path(__file__).resolve().parents[1] / "fixtures" / "plan.md").read_text(encoding="utf-8")


def hook(monkeypatch, capsys, payload) -> dict | None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(payload if isinstance(payload, str) else json.dumps(payload)))
    assert main(["hook"]) == 0
    out = capsys.readouterr().out
    return json.loads(out) if out.strip() else None


def bash(command: str, cwd) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)}


@pytest.fixture
def started(tmp_path, monkeypatch, capsys):
    path = init_repo(tmp_path / "repo")
    git(path, "commit", "-q", "--allow-empty", "-m", "base")
    (path / ".ownit").mkdir()
    (path / ".ownit" / "config.json").write_text('{"integration_branch": "main"}')
    monkeypatch.chdir(path)
    main(["start", "tags", "--json"])
    capsys.readouterr()
    shared = state.shared_dir(GitRepo(str(path)), "tags")
    scoping.seed(shared, PLAN)
    return Path(shared)


@pytest.mark.parametrize("command", ["ownit verdict abc approve", "cd x && ownit  attest --interview passed",
                                     "ownit seed tags --json", "ownit profile --set domain-science"])
def test_agents_cannot_record_verdicts(monkeypatch, capsys, tmp_path, command):
    decision = hook(monkeypatch, capsys, bash(command, tmp_path))
    assert decision["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("command", [
    "ownit --json verdict abc approve --force",  # a global flag before the subcommand runs the same command
    "ownit --json seed --feature tags",
    '"ownit" verdict abc approve',
    "'ownit' 'attest' --interview passed",
    "python -m ownit.cli verdict abc approve",
    "/home/me/bin/ownit discard tags",
    "ownit profile --json --set domain-science",
    "ownit config --set require_quiz=false",  # the settings are the engineer's too
    "ownit config --json --set test_command=true",
])
def test_the_engineers_commands_are_denied_however_ownit_is_spelled(monkeypatch, capsys, tmp_path, command):
    decision = hook(monkeypatch, capsys, bash(command, tmp_path))
    assert decision["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("command", ["ownit config --json", "ownit profile --json", "ownit status --feature seed",
                                     "ownit commit 1 -m 'seed the config --set docs' --json", "ownit --json next"])
def test_commands_that_only_look_like_the_engineers_pass(monkeypatch, capsys, tmp_path, command):
    assert hook(monkeypatch, capsys, bash(command, tmp_path)) is None


@pytest.mark.parametrize("argv", [["verdict", "abc", "approve"], ["seed"], ["attest", "--interview", "passed"],
                                  ["allow", "Bash(rm:*)"], ["discard", "tags"], ["config", "--set", "require_quiz=false"],
                                  ["profile", "--set", "domain-science"]])
def test_the_engineers_commands_refuse_inside_the_coders_worktree(monkeypatch, capsys, started, argv):
    """The hook reads shell text and can be fooled (`O=verdict; ownit $O ...`); the command itself is the backstop."""
    monkeypatch.chdir(started / state.WORKTREE_DIR)
    assert main([*argv, "--json"]) == 3
    assert "engineer's to run" in json.loads(capsys.readouterr().out)["error"]


def test_the_coders_own_commands_still_run_in_its_worktree(monkeypatch, capsys, started):
    monkeypatch.chdir(started / state.WORKTREE_DIR)
    assert main(["config", "--json"]) == 0 and main(["status", "--json"]) == 0


def test_other_calls_and_garbage_are_allowed(monkeypatch, capsys, tmp_path):
    assert hook(monkeypatch, capsys, bash("ls", tmp_path)) is None
    assert hook(monkeypatch, capsys, "not json") is None
    assert hook(monkeypatch, capsys, {"tool_name": "Read", "tool_input": {}, "cwd": "/nonexistent"}) is None


def test_coder_is_stopped_once_when_scoping_changes(monkeypatch, capsys, started):
    work = started / state.WORKTREE_DIR
    assert hook(monkeypatch, capsys, bash("ls", work)) is None  # first call: just remembers
    scoping.add_entry(str(started), "patch", "split on commas", "me@x", step=1, sha="abc1234")
    decision = hook(monkeypatch, capsys, bash("ls", work))
    assert "S1 patch #1 abc1234: split on commas" in decision["hookSpecificOutput"]["permissionDecisionReason"]
    assert hook(monkeypatch, capsys, bash("ls", work)) is None  # seen now


def test_explain_next_passes_and_other_sessions_are_not_stopped(monkeypatch, capsys, started):
    work = started / state.WORKTREE_DIR
    hook(monkeypatch, capsys, bash("ls", work))
    scoping.add_entry(str(started), "steer", "go", "me@x")
    assert hook(monkeypatch, capsys, bash("ownit next --json", work)) is None
    main_checkout = started.parents[2]  # .git/ownit/tags -> repo
    assert hook(monkeypatch, capsys, bash("ls", main_checkout)) is None


def test_the_hook_finds_the_coder_without_running_git(monkeypatch, capsys, started):
    work = started / state.WORKTREE_DIR
    sub = work / "notes"
    sub.mkdir(exist_ok=True)
    hook(monkeypatch, capsys, bash("ls", sub))  # remembers scoping.md
    scoping.add_entry(str(started), "steer", "go", "me@x")

    def no_git(*args, **kwargs):
        raise AssertionError(f"the hook ran a process: {args}")

    monkeypatch.setattr("subprocess.run", no_git)
    decision = hook(monkeypatch, capsys, bash("ls", sub))  # from a folder inside the worktree too
    assert decision["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert hook(monkeypatch, capsys, {"hook_event_name": "PostToolUse", "tool_name": "Bash", "cwd": str(sub)}) is None


def test_init_takes_out_the_old_after_tool_hook(tmp_path):
    repo = init_repo(tmp_path / "repo")
    git(repo, "commit", "-q", "--allow-empty", "-m", "base")
    (repo / ".claude").mkdir()
    mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "my-linter"}]}
    old = {"hooks": {"PostToolUse": [install.HOOK, mine], "Stop": []}}
    (repo / ".claude" / "settings.json").write_text(json.dumps(old))
    install.run_init(repo)
    settings = json.loads((repo / ".claude" / "settings.json").read_text())
    assert settings["hooks"]["PostToolUse"] == [mine]  # only OwnIt's own entry goes
    (repo / ".claude" / "settings.json").write_text(json.dumps({"hooks": {"PostToolUse": [install.HOOK]}}))
    install.run_init(repo)
    assert "PostToolUse" not in json.loads((repo / ".claude" / "settings.json").read_text())["hooks"]


def test_a_permission_banner_clears_on_the_next_tool_call(monkeypatch, capsys, started):
    work = started / state.WORKTREE_DIR
    repo = GitRepo(str(started.parents[2]))
    note = {"hook_event_name": "Notification", "message": "Claude needs your permission to use Bash", "cwd": str(work)}
    hook(monkeypatch, capsys, note)
    assert state.coder_waiting(repo, "tags") is not None
    hook(monkeypatch, capsys, {"hook_event_name": "PreToolUse", **bash("ls", work)})
    assert state.coder_waiting(repo, "tags") is None


def test_init_writes_and_merges(tmp_path):
    repo = init_repo(tmp_path / "repo")
    git(repo, "commit", "-q", "--allow-empty", "-m", "base")
    (repo / ".claude").mkdir()
    (repo / ".claude" / "settings.json").write_text('{"model": "opus", "hooks": {"PreToolUse": []}}')
    written = install.run_init(repo)
    settings = json.loads((repo / ".claude" / "settings.json").read_text())
    assert settings["model"] == "opus"
    assert settings["hooks"]["PreToolUse"] == [install.HOOK]
    assert json.loads((repo / ".ownit" / "config.json").read_text())["integration_branch"] == "main"
    assert (repo / ".claude" / "skills" / "ownit-code" / "SKILL.md").exists()
    assert (repo / ".claude" / "skills" / "ownit-review" / "docs" / "pre-flight-check.md").exists()  # docs travel too
    assert len(written) == 2 + sum(len(install.skill_files(name)) for name in install.SKILLS)
    assert settings["permissions"]["allow"] == list(install.ALLOW)
    assert set(settings["hooks"]) == set(install.HOOK_EVENTS)
    install.run_init(repo)  # again: neither the hook nor the allow list is added twice
    again = json.loads((repo / ".claude" / "settings.json").read_text())
    assert again["hooks"]["PreToolUse"] == [install.HOOK] and again["permissions"]["allow"] == list(install.ALLOW)


def test_init_refuses_when_the_install_has_no_skills(tmp_path, monkeypatch):
    """A plain `pip install` has the package but not skills/: init says so and writes nothing."""
    repo = init_repo(tmp_path / "repo")
    monkeypatch.setattr(install, "SKILLS_SRC", tmp_path / "no-skills-here")
    with pytest.raises(OwnItError, match="was not found"):
        install.run_init(repo)
    assert not (repo / ".ownit").exists() and not (repo / ".claude").exists()


def test_init_refuses_a_symlinked_settings_dir(tmp_path):
    repo = init_repo(tmp_path / "repo")
    git(repo, "commit", "-q", "--allow-empty", "-m", "base")
    (tmp_path / "elsewhere").mkdir()
    (repo / ".claude").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(Exception) as info:
        install.run_init(repo)
    assert "symbolic link" in str(info.value)
    shutil.rmtree(tmp_path / "elsewhere")


def test_the_panel_learns_when_the_coder_waits(monkeypatch, capsys, started):
    work = started / state.WORKTREE_DIR
    repo = GitRepo(str(started.parents[2]))
    note = {"hook_event_name": "Notification", "message": "Claude needs your permission to use Bash", "cwd": str(work)}
    assert hook(monkeypatch, capsys, note) is None
    assert state.coder_waiting(repo, "tags")["message"] == "Claude needs your permission to use Bash"
    assert hook(monkeypatch, capsys, {"hook_event_name": "PostToolUse", "tool_name": "Bash", "cwd": str(work)}) is None
    assert state.coder_waiting(repo, "tags") is None
    other = {"hook_event_name": "Notification", "message": "x", "cwd": str(started.parents[2])}  # not the coder
    hook(monkeypatch, capsys, other)
    assert state.coder_waiting(repo, "tags") is None


def test_the_banner_names_the_command_the_coder_is_asking_about(monkeypatch, capsys, started):
    work = started / state.WORKTREE_DIR
    repo = GitRepo(str(started.parents[2]))
    hook(monkeypatch, capsys, {"hook_event_name": "PreToolUse", **bash("pip install pyyaml", work)})
    hook(monkeypatch, capsys, {"hook_event_name": "Notification", "message": "Claude needs your permission", "cwd": str(work)})
    waiting = state.coder_waiting(repo, "tags")
    assert waiting["tool"] == "Bash" and waiting["command"] == "pip install pyyaml"


@pytest.mark.parametrize("command", ["ownit discard tags", "ownit allow 'Bash(rm:*)'"])
def test_agents_cannot_discard_or_widen_their_own_permissions(monkeypatch, capsys, tmp_path, command):
    assert hook(monkeypatch, capsys, bash(command, tmp_path))["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_allow_writes_an_ignored_local_rule_for_the_coder(monkeypatch, capsys, started):
    assert main(["allow", "Bash(pytest:*)", "--feature", "tags", "--json"]) == 0
    main(["allow", "Bash(pytest:*)", "--feature", "tags", "--json"])  # twice: one rule
    capsys.readouterr()
    work = started / state.WORKTREE_DIR
    local = json.loads((work / ".claude" / "settings.local.json").read_text())
    assert local["permissions"]["allow"] == ["Bash(pytest:*)"]
    assert git(work, "status", "--porcelain").stdout.strip() == ""  # ignored: the coder never commits it
    assert main(["allow", "rm -rf /", "--feature", "tags", "--json"]) == 2


def test_init_commit_and_start_needs_committed_setup(tmp_path, monkeypatch, capsys):
    repo = init_repo(tmp_path / "repo")
    git(repo, "commit", "-q", "--allow-empty", "-m", "base")
    monkeypatch.chdir(repo)
    install.run_init(repo)  # written, not committed
    assert main(["start", "tags", "--json"]) == 2
    assert "uncommitted" in json.loads(capsys.readouterr().out)["error"]
    assert main(["init", "--commit", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["committed"] and git(repo, "status", "--porcelain", "--", ".claude").stdout == ""
    assert main(["start", "tags", "--json"]) == 0


def test_discard_removes_everything(monkeypatch, capsys, started):
    repo = GitRepo(str(started.parents[2]))
    assert main(["discard", "tags", "--json"]) == 0
    assert not started.exists()
    assert repo.git("rev-parse", "--verify", "-q", "refs/heads/ownit/tags", check=False).returncode != 0
    assert repo.git("rev-parse", "--verify", "-q", "refs/heads/ownit-work/tags", check=False).returncode != 0
    assert main(["discard", "tags", "--json"]) == 2
    assert main(["start", "tags", "--json"]) == 0  # the name is free again


def test_an_idle_reminder_is_not_a_request(monkeypatch, capsys, started):
    work = started / state.WORKTREE_DIR
    repo = GitRepo(str(started.parents[2]))
    idle = {"hook_event_name": "Notification", "notification_type": "idle_prompt",
            "message": "Claude is waiting for your input", "cwd": str(work)}
    hook(monkeypatch, capsys, idle)
    assert state.coder_waiting(repo, "tags") is None
    asked = {**idle, "notification_type": "permission_prompt", "message": "Claude needs your permission to use Bash"}
    hook(monkeypatch, capsys, asked)
    assert state.coder_waiting(repo, "tags") is not None


def test_a_stopped_coder_is_marked_idle_until_it_moves(monkeypatch, capsys, started):
    work = str(started / state.WORKTREE_DIR)
    repo = GitRepo(str(started.parents[2]))
    hook(monkeypatch, capsys, {"hook_event_name": "Stop", "cwd": work})
    assert state.coder_idle(repo, "tags")
    hook(monkeypatch, capsys, {"hook_event_name": "UserPromptSubmit", "cwd": work})
    assert not state.coder_idle(repo, "tags")
    hook(monkeypatch, capsys, {"hook_event_name": "Stop", "cwd": work})
    hook(monkeypatch, capsys, {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                               "tool_input": {"command": "ownit next --json"}, "cwd": work})
    assert not state.coder_idle(repo, "tags")


@pytest.mark.parametrize("command", [
    "cd /c/repo && echo 'summary' | ownit spec --feature test --json",
    "cd /c/repo && python -m ownit profile --json",
    "printf x | ownit plan save --feature test --json",
    "py -3 -m ownit status --json",
])
def test_wrapped_explain_commands_get_told_how_to_run_them(monkeypatch, capsys, tmp_path, command):
    payload = {**bash(command, tmp_path), "permission_mode": "dontAsk"}
    decision = hook(monkeypatch, capsys, payload)["hookSpecificOutput"]
    assert decision["permissionDecision"] == "deny"
    assert "exactly as your skill writes them" in decision["permissionDecisionReason"]


def test_plain_explain_commands_and_the_coder_are_left_alone(monkeypatch, capsys, tmp_path):
    plain = "ownit spec --feature test --json <<'SPEC'\nThe engineer's summary | with a pipe in it\nSPEC"
    assert hook(monkeypatch, capsys, {**bash(plain, tmp_path), "permission_mode": "dontAsk"}) is None
    wrapped = "cd x && ownit status --json"
    assert hook(monkeypatch, capsys, {**bash(wrapped, tmp_path), "permission_mode": "acceptEdits"}) is None


def test_init_replaces_explains_old_grill_me_but_not_an_own_one(tmp_path):
    repo = init_repo(tmp_path / "repo")
    git(repo, "commit", "-q", "--allow-empty", "-m", "base")
    old = repo / ".claude" / "skills" / "grill-me" / "SKILL.md"
    old.parent.mkdir(parents=True)
    old.write_text("---\nname: grill-me\n---\nHand it over with `explain plan save --feature f --json`.\n")
    install.run_init(repo)
    assert not old.exists() and (repo / ".claude" / "skills" / "ownit-grill-me" / "SKILL.md").exists()
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text("---\nname: grill-me\n---\nInterview the user relentlessly.\n")  # the engineer's own skill
    install.run_init(repo)
    assert old.exists()


def test_init_upgrades_a_repository_set_up_by_explain(tmp_path):
    """OwnIt was called Explain: its config dir, hook, allow rules, skills and notes move to the new names."""
    repo = init_repo(tmp_path / "repo")
    (repo / ".explain").mkdir()
    (repo / ".explain" / "config.json").write_text('{"integration_branch": "main", "max_unverified": 3}')
    (repo / ".explain" / "profile.md").write_text("# Repo profile\n")
    old_hook = {"matcher": "*", "hooks": [{"type": "command", "command": "explain hook"}]}
    mine = {"matcher": "Bash", "hooks": [{"type": "command", "command": "my-linter"}]}
    (repo / ".claude").mkdir()
    (repo / ".claude" / "settings.json").write_text(json.dumps({
        "hooks": {"PreToolUse": [old_hook, mine], "Stop": [{"hooks": old_hook["hooks"]}]},
        "permissions": {"allow": ["Bash(explain next:*)", "Bash(make:*)"]}}))
    for name in ("explain-code", "explain-review"):
        (repo / ".claude" / "skills" / name / "docs").mkdir(parents=True)
        (repo / ".claude" / "skills" / name / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
        (repo / ".claude" / "skills" / name / "docs" / "README.md").write_text("old docs\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "set up by Explain")
    git(repo, "notes", "--ref", "refs/notes/explain", "add", "-m", "review record", "HEAD")

    install.run_init(repo)
    assert not (repo / ".explain").exists()
    assert json.loads((repo / ".ownit" / "config.json").read_text())["max_unverified"] == 3  # kept, not rewritten
    assert (repo / ".ownit" / "profile.md").exists()
    settings = json.loads((repo / ".claude" / "settings.json").read_text())
    assert settings["hooks"]["PreToolUse"] == [mine, install.HOOK]
    assert settings["hooks"]["Stop"] == [install.HOOK_EVENTS["Stop"]]
    assert "Bash(explain next:*)" not in settings["permissions"]["allow"]
    assert "Bash(make:*)" in settings["permissions"]["allow"]
    assert not (repo / ".claude" / "skills" / "explain-code").exists()
    assert not (repo / ".claude" / "skills" / "explain-review").exists()
    assert git(repo, "notes", "--ref", "refs/notes/ownit", "show", "HEAD").stdout.strip() == "review record"

    assert install.commit_setup(repo)
    tracked = git(repo, "ls-files").stdout.split()
    assert ".ownit/config.json" in tracked and ".ownit/profile.md" in tracked
    assert not any(p.startswith((".explain/", ".claude/skills/explain-")) for p in tracked)
    install.run_init(repo)  # again: nothing left to move
    assert install.commit_setup(repo) is None


def test_a_plan_that_mentions_engineer_commands_can_be_saved(monkeypatch, capsys, tmp_path):
    plan = ("ownit plan save --feature test --json <<'PLAN'\n"
            "acceptance: the coder cannot run ownit verdict or ownit seed\nPLAN")
    assert hook(monkeypatch, capsys, {**bash(plan, tmp_path), "permission_mode": "dontAsk"}) is None
    hidden = "bash <<'X'\nownit verdict abc approve\nX"  # a heredoc that runs is still checked whole
    assert hook(monkeypatch, capsys, bash(hidden, tmp_path))["hookSpecificOutput"]["permissionDecision"] == "deny"
    chained = "ownit plan save --json <<'PLAN'\nx\nPLAN\nownit verdict abc approve"  # nothing may follow
    assert hook(monkeypatch, capsys, bash(chained, tmp_path))["hookSpecificOutput"]["permissionDecision"] == "deny"
    sneaky = "ownit plan save --json <<'P'\nx\nP\nownit verdict abc approve\nP"  # the heredoc ends at the first P
    assert hook(monkeypatch, capsys, bash(sneaky, tmp_path))["hookSpecificOutput"]["permissionDecision"] == "deny"
    # An unquoted tag: the shell runs `...` and $(...) inside the text, so the text is checked like any command.
    for body in ("Approve with `ownit seed --feature test`", "$(ownit verdict abc approve --force)"):
        unquoted = f"ownit spec --feature test --json <<SPEC\n{body}\nSPEC"
        assert hook(monkeypatch, capsys, bash(unquoted, tmp_path))["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("command", ["ownit quiz abc --result pass --summary ok --json",
                                     "ownit explanation abc --json", "ownit engineer --kind solid --text x",
                                     "ownit interview --assessment pass --summary ok"])
def test_the_coder_cannot_record_the_explainers_records(monkeypatch, capsys, started, command):
    work = started / state.WORKTREE_DIR
    decision = hook(monkeypatch, capsys, bash(command, work))["hookSpecificOutput"]
    assert decision["permissionDecision"] == "deny"
    assert "explainer's to record" in decision["permissionDecisionReason"]
    # The explainer, in the main checkout, still can.
    assert hook(monkeypatch, capsys, bash(command, started.parents[2])) is None


def test_the_coder_edits_only_its_worktree(monkeypatch, capsys, started):
    work = started / state.WORKTREE_DIR

    def write(path):
        return hook(monkeypatch, capsys, {"tool_name": "Write", "tool_input": {"file_path": str(path), "content": "x"},
                                          "cwd": str(work)})

    decision = write(started / "quiz" / "abc.json")["hookSpecificOutput"]
    assert decision["permissionDecision"] == "deny"
    assert "outside your worktree" in decision["permissionDecisionReason"]
    assert write(work / "notes" / "model.py") is None
    assert hook(monkeypatch, capsys, {"tool_name": "Edit", "tool_input": {"file_path": "../scoping.md"},
                                      "cwd": str(work)})["hookSpecificOutput"]["permissionDecision"] == "deny"
