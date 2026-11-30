"""`ownit init`: config, the Claude Code hook, skills (FR-17).

OwnIt latches onto the engineer's own harness (docs/FLOW.md "Hosting the
agents"). MVP1 agents use the CLI, so there is no .mcp.json yet:
.claude/settings.json gets hooks running `ownit hook` and an allow
list for the coder's routine commands, and the
skills (each SKILL.md with its docs/ folder) are copied to .claude/skills/. Existing settings are merged, never replaced.

Pattern source: init.py lines 257-700 @ c892880 (detect_git_context,
validate_policy_a, vendor_skill). Only the symlink guard is copied so far.
"""

import json
import shutil
from pathlib import Path

from ownit.config import CONFIG_RELPATH
from ownit.errors import EXIT_USAGE, OwnItError
from ownit.gitops import NOTES_REF, GitRepo

SKILLS = ("ownit-grill-me", "ownit-code", "ownit-review", "ponytail")
SKILLS_SRC = Path(__file__).resolve().parents[2] / "skills"  # the OwnIt checkout (editable install), or the VSIX

# Upgrading a repository set up under OwnIt's earlier name, Explain: init moves .explain/ to .ownit/, swaps the
# `explain hook` entries and `Bash(explain ...)` allow rules for the new ones, copies the review notes to the new
# ref and removes the skills it installed under the old names. grill-me is a name engineers' own skills also use, so
# that one goes only when it is ours (it hands the plan to `explain plan save`); the explain-* folders always were.
OLD_DIR = ".explain"
OLD_HOOK_COMMAND = "explain hook"
OLD_ALLOW_PREFIX = "Bash(explain "
OLD_NOTES_REF = "refs/notes/explain"
LEGACY_SKILLS = ("grill-me", "explain-grill-me", "explain-code", "explain-review")
LEGACY_MARK = "explain plan save"


def _legacy_skills(repo_root: Path) -> list[Path]:
    """The folders of skills OwnIt installed under an old name that are still in this checkout."""
    found = []
    for name in LEGACY_SKILLS:
        try:
            text = (repo_root / ".claude" / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
        except OSError:
            continue
        if name != "grill-me" or LEGACY_MARK in text:
            found.append(repo_root / ".claude" / "skills" / name)
    return found


def _remove_legacy_skill(folder: Path) -> None:
    if folder.name == "grill-me":  # only our SKILL.md; anything the engineer added next to it stays
        (folder / "SKILL.md").unlink()
        try:
            folder.rmdir()
        except OSError:
            pass
    else:
        shutil.rmtree(folder)


def _is_old_hook(entry: object) -> bool:
    return isinstance(entry, dict) and any(isinstance(h, dict) and h.get("command") == OLD_HOOK_COMMAND
                                           for h in entry.get("hooks", []))


def migrate_from_explain(repo_root: Path) -> None:
    """Move what Explain left in this repository to OwnIt's names. Safe to run again; settings are handled by
    run_init, which rewrites them anyway."""
    old, new = repo_root / OLD_DIR, repo_root / CONFIG_RELPATH
    if old.is_dir() and not new.parent.exists():
        _guard(repo_root, new.parent)
        old.rename(new.parent)
    repo = GitRepo(str(repo_root))
    old_notes = repo.git("rev-parse", "--verify", "-q", OLD_NOTES_REF, check=False).stdout.strip()
    if old_notes and repo.git("rev-parse", "--verify", "-q", NOTES_REF, check=False).returncode != 0:
        repo.git("update-ref", NOTES_REF, old_notes)
HOOK = {"matcher": "*", "hooks": [{"type": "command", "command": "ownit hook"}]}
# PreToolUse decides; the others only tell the panel when the coder waits on the engineer (ownit.hook.track).
HOOK_EVENTS = {
    "PreToolUse": HOOK,
    "Notification": HOOK,
    "UserPromptSubmit": {"hooks": HOOK["hooks"]},
    "Stop": {"hooks": HOOK["hooks"]},
}
# The coder's routine commands, so its terminal only asks about the unusual ones.
# The panel starts the coder with --permission-mode bypassPermissions (its worktree is under .git, where Claude Code
# asks before every edit otherwise), so this list matters when the coder is started by hand.
ALLOW = ("Bash(ownit next:*)", "Bash(ownit commit:*)", "Bash(ownit status:*)", "Bash(ownit test:*)",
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
                "ownit init writes real files inside the repository and "
                "does not write through symlinks. "
                "Remove the symlink or commit a real copy, then re-run."
            )
        curr = curr.parent
# --- end salvaged init.py 349-374 ---


def _guard(repo_root: Path, target: Path) -> Path:
    try:
        ensure_no_symlink_in_path(repo_root, target)
    except RuntimeError as exc:
        raise OwnItError(EXIT_USAGE, str(exc)) from None
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def skill_files(name: str) -> list[Path]:
    """A skill's files relative to its folder: SKILL.md and its docs (docs/*.md), so agents and engineers can read
    how things work from the installed copy."""
    root = SKILLS_SRC / name
    if not (root / "SKILL.md").is_file():
        # A plain `pip install` carries the package but not the skills: say so, instead of an init that reports
        # success and leaves the agents without their instructions.
        raise OwnItError(EXIT_USAGE, f"OwnIt's skill {name!r} was not found at {root}. Install OwnIt from its "
                                     "checkout (pip install -e .) or use the VS Code extension, which carries the skills.")
    return sorted(p.relative_to(root) for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def setup_paths(repo_root: Path) -> list[Path]:
    """Everything init manages, whether or not this run changed it."""
    paths = [repo_root / CONFIG_RELPATH, repo_root / ".claude" / "settings.json"]
    paths += [repo_root / ".claude" / "skills" / name / rel for name in SKILLS for rel in skill_files(name)]
    return [p for p in paths if p.exists()]


def commit_setup(repo_root: Path) -> str | None:
    """Commit OwnIt's setup files, so features started from here give the coder the hooks, skills and allow
    list. Returns the commit, or None when they were already committed."""
    repo = GitRepo(str(repo_root))
    paths = [str(p.relative_to(repo_root)) for p in setup_paths(repo_root)]
    # -f: many repos ignore .claude/ (personal settings). These files are OwnIt's and must be committed anyway,
    # or the coder's worktree would start without the hooks and skills. Only these exact paths are forced.
    repo.git("add", "-f", "--", *paths)
    # What init moved or removed while upgrading from Explain leaves the index too.
    gone = [OLD_DIR] + [(Path(".claude") / "skills" / name).as_posix() for name in LEGACY_SKILLS]
    for old in gone:
        if not (repo_root / old).exists() and repo.out("ls-files", "--", old):
            repo.git("rm", "-r", "-q", "--cached", "--", old)
            paths.append(old)
            moved = repo_root / ".ownit" / "profile.md"  # came along with the config from .explain/
            if old == OLD_DIR and moved.exists():
                repo.git("add", "--", moved.relative_to(repo_root).as_posix())
                paths.append(moved.relative_to(repo_root).as_posix())
    if not repo.out("diff", "--cached", "--name-only", "--", *paths):
        return None
    repo.git("commit", "-q", "-m", "OwnIt: set up this repository", "--", *paths)
    return repo.out("rev-parse", "HEAD")


def run_init(repo_root: Path) -> list[Path]:
    """Write .ownit/config.json (if missing), the PreToolUse hook and the
    skills; return the paths written."""
    repo_root = Path(repo_root)
    written = []
    for name in SKILLS:
        skill_files(name)  # refuses before anything is written when this install carries no skills
    migrate_from_explain(repo_root)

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
        raise OwnItError(EXIT_USAGE, f"{settings_path} is not valid JSON ({exc}); fix it, then re-run") from None
    before = json.dumps(settings, sort_keys=True)
    # Older versions also ran the hook after every tool call. That doubled its cost per call for nothing the next
    # PreToolUse does not do too, so a re-run of init takes OwnIt's own entry out again (anyone else's stays).
    after = settings.get("hooks", {}).get("PostToolUse")
    if isinstance(after, list) and HOOK in after:
        after.remove(HOOK)
        if not after:
            del settings["hooks"]["PostToolUse"]
    for event, entries in list(settings.get("hooks", {}).items()):  # Explain's hook, under its old command name
        if isinstance(entries, list) and any(_is_old_hook(e) for e in entries):
            settings["hooks"][event] = [e for e in entries if not _is_old_hook(e)]
    if isinstance(settings.get("permissions", {}).get("allow"), list):
        settings["permissions"]["allow"] = [r for r in settings["permissions"]["allow"]
                                            if not (isinstance(r, str) and r.startswith(OLD_ALLOW_PREFIX))]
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
    for folder in _legacy_skills(repo_root):
        _remove_legacy_skill(folder)
    return written
