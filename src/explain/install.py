"""`explain init`: config, the Claude Code hook, skills (FR-17).

Explain latches onto the engineer's own harness (docs/FLOW.md "Hosting the
agents"). MVP1 agents use the CLI, so there is no .mcp.json yet:
.claude/settings.json gets hooks running `explain hook` and an allow
list for the coder's routine commands, and the
skills (each SKILL.md with its docs/ folder) are copied to .claude/skills/. Existing settings are merged, never replaced.

Pattern source: init.py lines 257-700 @ c892880 (detect_git_context,
validate_policy_a, vendor_skill). Only the symlink guard is copied so far.
"""

import json
import shutil
from pathlib import Path

from explain.config import CONFIG_RELPATH
from explain.errors import EXIT_USAGE, ExplainError
from explain.gitops import GitRepo

SKILLS = ("explain-grill-me", "explain-code", "explain-review", "ponytail")
SKILLS_SRC = Path(__file__).resolve().parents[2] / "skills"  # the explain checkout (editable install)
# Explain's planning skill used to be .claude/skills/grill-me, a name engineers' own skills also use. init removes
# that old copy, but only when it is Explain's (it hands the plan to `explain plan save`), never someone's own.
LEGACY_SKILL = Path(".claude") / "skills" / "grill-me" / "SKILL.md"
LEGACY_MARK = "explain plan save"


def _legacy_skill(repo_root: Path) -> Path | None:
    path = repo_root / LEGACY_SKILL
    try:
        return path if LEGACY_MARK in path.read_text(encoding="utf-8") else None
    except OSError:
        return None
HOOK = {"matcher": "*", "hooks": [{"type": "command", "command": "explain hook"}]}
# PreToolUse decides; the others only tell the panel when the coder waits on the engineer (explain.hook.track).
HOOK_EVENTS = {
    "PreToolUse": HOOK,
    "Notification": HOOK,
    "UserPromptSubmit": {"hooks": HOOK["hooks"]},
    "Stop": {"hooks": HOOK["hooks"]},
}
# The coder's routine commands, so its terminal only asks about the unusual ones.
# The panel starts the coder with --permission-mode bypassPermissions (its worktree is under .git, where Claude Code
# asks before every edit otherwise), so this list matters when the coder is started by hand.
ALLOW = ("Bash(explain next:*)", "Bash(explain commit:*)", "Bash(explain status:*)", "Bash(explain test:*)",
         "Bash(python -m pytest:*)",
         "Bash(pytest:*)", "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git show:*)")


# --- salvaged: jerrylin96/git-signoff init.py lines 349-374 @ c892880 ---
def ensure_no_symlink_in_path(repo_root: Path, target: Path) -> None:
    """Refuse to write through a symlink anywhere between repo_root and target.

    Scaffold writers create real files inside the repository. A symlinked
    README.md, ``.github/workflows``, or ``.git-signoff`` would otherwise redirect
    the write outside the repository while init reports success. The path is
    never resolved: every component from the target up to (but excluding)
    repo_root is inspected lexically with ``is_symlink``, so a dangling link is
    refused as well.
    """
    target = Path(target)
    try:
        target.relative_to(repo_root)
    except ValueError:
        raise RuntimeError(f"Refusing to write outside the repository: {target} is not under {repo_root}.") from None
    curr = target
    while curr != repo_root and curr != curr.parent:
        if curr.is_symlink():
            rel = curr.relative_to(repo_root)
            raise RuntimeError(
                f"Destination {rel} is a symbolic link. "
                "explain init writes real files inside the repository and "
                "does not write through symlinks. "
                "Remove the symlink or commit a real copy, then re-run."
            )
        curr = curr.parent
# --- end salvaged init.py 349-374 ---


def _guard(repo_root: Path, target: Path) -> Path:
    try:
        ensure_no_symlink_in_path(repo_root, target)
    except RuntimeError as exc:
        raise ExplainError(EXIT_USAGE, str(exc)) from None
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def skill_files(name: str) -> list[Path]:
    """A skill's files relative to its folder: SKILL.md and its docs (docs/*.md), so agents and engineers can read
    how things work from the installed copy."""
    root = SKILLS_SRC / name
    return sorted(p.relative_to(root) for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def setup_paths(repo_root: Path) -> list[Path]:
    """Everything init manages, whether or not this run changed it."""
    paths = [repo_root / CONFIG_RELPATH, repo_root / ".claude" / "settings.json"]
    paths += [repo_root / ".claude" / "skills" / name / rel for name in SKILLS for rel in skill_files(name)]
    return [p for p in paths if p.exists()]


def commit_setup(repo_root: Path) -> str | None:
    """Commit Explain's setup files, so features started from here give the coder the hooks, skills and allow
    list. Returns the commit, or None when they were already committed."""
    repo = GitRepo(str(repo_root))
    paths = [str(p.relative_to(repo_root)) for p in setup_paths(repo_root)]
    # -f: many repos ignore .claude/ (personal settings). These files are Explain's and must be committed anyway,
    # or the coder's worktree would start without the hooks and skills. Only these exact paths are forced.
    repo.git("add", "-f", "--", *paths)
    legacy = LEGACY_SKILL.as_posix()
    if not (repo_root / LEGACY_SKILL).exists() and repo.out("ls-files", "--", legacy):
        repo.git("rm", "-q", "--cached", "--", legacy)  # init removed Explain's old grill-me copy
        paths.append(legacy)
    if not repo.out("diff", "--cached", "--name-only", "--", *paths):
        return None
    repo.git("commit", "-q", "-m", "Explain: set up this repository", "--", *paths)
    return repo.out("rev-parse", "HEAD")


def run_init(repo_root: Path) -> list[Path]:
    """Write .explain/config.json (if missing), the PreToolUse hook and the
    skills; return the paths written."""
    repo_root = Path(repo_root)
    written = []

    config = _guard(repo_root, repo_root / CONFIG_RELPATH)
    if not config.exists():
        branch = GitRepo(str(repo_root)).git("rev-parse", "--abbrev-ref", "HEAD", check=False).stdout.strip()
        config.write_text(json.dumps({"integration_branch": branch or None, "max_unverified": 2}, indent=2) + "\n")
        written.append(config)

    settings_path = _guard(repo_root, repo_root / ".claude" / "settings.json")
    try:
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        settings = {}
    except ValueError as exc:
        raise ExplainError(EXIT_USAGE, f"{settings_path} is not valid JSON ({exc}); fix it, then re-run") from None
    before = json.dumps(settings, sort_keys=True)
    # Older versions also ran the hook after every tool call. That doubled its cost per call for nothing the next
    # PreToolUse does not do too, so a re-run of init takes Explain's own entry out again (anyone else's stays).
    after = settings.get("hooks", {}).get("PostToolUse")
    if isinstance(after, list) and HOOK in after:
        after.remove(HOOK)
        if not after:
            del settings["hooks"]["PostToolUse"]
    for event, entry in HOOK_EVENTS.items():
        hooks = settings.setdefault("hooks", {}).setdefault(event, [])
        if entry not in hooks:
            hooks.append(entry)
    allow = settings.setdefault("permissions", {}).setdefault("allow", [])
    allow += [rule for rule in ALLOW if rule not in allow]
    if json.dumps(settings, sort_keys=True) != before:
        settings_path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
        written.append(settings_path)

    for name in SKILLS:
        for rel in skill_files(name):
            target = _guard(repo_root, repo_root / ".claude" / "skills" / name / rel)
            shutil.copyfile(SKILLS_SRC / name / rel, target)
            written.append(target)
    legacy = _legacy_skill(repo_root)
    if legacy is not None:
        legacy.unlink()
        try:
            legacy.parent.rmdir()  # only if nothing else is in it
        except OSError:
            pass
    return written
