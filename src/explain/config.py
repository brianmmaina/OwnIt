"""Repository settings in .explain/config.json (committed)."""

import json
import os
import re
from typing import Mapping

from explain.errors import EXIT_USAGE, ExplainError
from explain.gitops import GitRepo

CONFIG_RELPATH = os.path.join(".explain", "config.json")
BRANCH_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")

DEFAULTS = {
    "max_unverified": 2,  # N: commits the coder may be ahead of B (approved)
    "integration_branch": None,  # the target branch; None means origin/HEAD
    "require_quiz": True,  # approve needs a passed quiz for that commit (explain verdict --force overrides)
    "test_command": None,  # what `explain test` runs at a commit; None: guessed (testing.command_for)
    "test_timeout": 300,  # seconds
    "quiz_questions": 5,  # true/false questions in each commit's first pre-flight round (3-10)
    "ponytail": "full",  # ponytail mode: lite, full, ultra, off
}

PONYTAIL_MODES = {"lite", "full", "ultra", "off"}


# --- salvaged: jerrylin96/git-signoff skills/git-signoff/attest.py lines 777-806 @ c892880 (path renamed; merge with DEFAULTS is new work) ---
def read_config(root: str) -> dict:
    """`.explain/config.json`, or {} when absent. Malformed is a usage error:
    a setting that silently fell back would point the interview at the wrong base."""
    path = os.path.join(root, CONFIG_RELPATH)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ExplainError(EXIT_USAGE, f"unreadable {CONFIG_RELPATH} ({exc}); fix or remove it.") from exc
    if not isinstance(data, dict):
        raise ExplainError(EXIT_USAGE, f"{CONFIG_RELPATH} must be a JSON object.")
    branch = data.get("integration_branch")
    if branch is not None and (not isinstance(branch, str) or not BRANCH_NAME_RE.match(branch)):
        raise ExplainError(EXIT_USAGE, f"{CONFIG_RELPATH}: integration_branch must be a branch name, got {branch!r}.")
    return data


def integration_branch(repo: GitRepo, config: Mapping[str, object]) -> tuple[str | None, str]:
    """(name, source): the configured integration branch, else the remote's
    default branch (origin/HEAD), else a local main or master, else the branch
    checked out (unless it is an explain branch), else None."""
    name = config.get("integration_branch")
    if isinstance(name, str) and name:
        return name, CONFIG_RELPATH
    proc = repo.git("symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD", check=False)
    head = proc.stdout.strip()
    if proc.returncode == 0 and "/" in head:
        return head.split("/", 1)[1], "origin/HEAD"
    # Not salvaged: many repos have a remote without origin/HEAD (pushed, never cloned), or no remote at all.
    for name in ("main", "master"):
        if repo.git("rev-parse", "--verify", "-q", f"refs/heads/{name}", check=False).returncode == 0:
            return name, f"local {name}"
    current = repo.git("symbolic-ref", "-q", "--short", "HEAD", check=False).stdout.strip()
    if current and not current.startswith(("explain/", "explain-work/")):
        return current, "current branch"
    return None, "none"
# --- end salvaged skills/git-signoff/attest.py 777-806 ---


SETTABLE = ("integration_branch", "max_unverified", "require_quiz", "test_command", "test_timeout", "quiz_questions", "ponytail")


def write(root: str, changes: Mapping[str, str]) -> dict:
    """Set keys in .explain/config.json (the settings page). Values come as
    strings; an empty integration_branch removes it (back to the default)."""
    data = read_config(root)
    for key, value in changes.items():
        if key not in SETTABLE:
            raise ExplainError(EXIT_USAGE, f"unknown setting {key!r}; settable: {', '.join(SETTABLE)}")
        if key == "require_quiz":
            if value.lower() not in ("true", "false"):
                raise ExplainError(EXIT_USAGE, f"require_quiz must be true or false, got {value!r}")
            data[key] = value.lower() == "true"
        elif key == "test_command":
            if value:
                data[key] = value
            else:
                data.pop(key, None)
        elif key == "test_timeout":
            if not value.isdigit() or not 10 <= int(value) <= 3600:
                raise ExplainError(EXIT_USAGE, "test_timeout must be a number of seconds between 10 and 3600")
            data[key] = int(value)
        elif key == "quiz_questions":
            if not value.isdigit() or not 3 <= int(value) <= 10:
                raise ExplainError(EXIT_USAGE, "quiz_questions must be a number between 3 and 10")
            data[key] = int(value)
        elif key == "max_unverified":
            try:
                number = int(value)
            except ValueError:
                raise ExplainError(EXIT_USAGE, f"max_unverified must be a number, got {value!r}") from None
            if not 1 <= number <= 10:
                raise ExplainError(EXIT_USAGE, "max_unverified must be between 1 and 10")
            data[key] = number
        elif key == "ponytail":
            if value not in PONYTAIL_MODES:
                raise ExplainError(EXIT_USAGE, f"ponytail must be one of {', '.join(sorted(PONYTAIL_MODES))}, got {value!r}")
            data[key] = value
        elif value:
            if not BRANCH_NAME_RE.match(value) or value.startswith(("explain/", "explain-work/")):
                raise ExplainError(EXIT_USAGE, f"integration_branch must be a branch name, got {value!r}")
            data[key] = value
        else:
            data.pop(key, None)
    path = os.path.join(root, CONFIG_RELPATH)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    return data


def load(root: str) -> dict:
    """read_config() over DEFAULTS: every key is present."""
    return {**DEFAULTS, **read_config(root)}
