"""Repository settings in .explain/config.json (committed).

Where this fits: S0 salvage. S2 reads batch_size (commit closes a batch) and
max_unverified_batches / high_grade_window (window.may_start_next). S4 reads
the explainer models. S7's `explain init` writes the file.
"""

import json
import os
import re
from typing import Mapping

from explain.errors import EXIT_USAGE, ExplainError
from explain.gitops import GitRepo

CONFIG_RELPATH = os.path.join(".explain", "config.json")
BRANCH_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")

DEFAULTS = {
    "batch_size": 2,
    "max_unverified_batches": 2,
    "high_grade_window": 1,
    "integration_branch": None,
    "explainer_model": "claude-haiku-5-5",
    "escalation_model": "claude-sonnet-5-5",
}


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
    default branch (origin/HEAD), else None."""
    name = config.get("integration_branch")
    if isinstance(name, str) and name:
        return name, CONFIG_RELPATH
    proc = repo.git("symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD", check=False)
    head = proc.stdout.strip()
    if proc.returncode == 0 and "/" in head:
        return head.split("/", 1)[1], "origin/HEAD"
    return None, "none"
# --- end salvaged skills/git-signoff/attest.py 777-806 ---
