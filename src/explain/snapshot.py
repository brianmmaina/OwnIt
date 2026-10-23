"""Batch fingerprints (FR-7, FR-8).

Adapted from git-signoff's learning-mode snapshot: _prepare_learning in
skills/git-signoff/attest.py lines 1086-1163 @ c892880 hashes base, head, diff,
staged/untracked state and profile into snapshot_id, and --check-snapshot
refuses with exit 3 when it changed. Explain hashes a commit range instead,
plus the plan revision the batch was built from.

Where this fits: S0. In S2, commit calls capture_diff + fingerprint when a
batch closes and writes the result into batch_closed; verdict.record compares
the reviewer's fingerprint with that one. S3's batch_get returns the same diff.
"""

import hashlib
import json

from explain.gitops import GitRepo

DIFF_ARGS = ("--no-optional-locks", "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--find-renames")


def capture_diff(repo: GitRepo, base: str, head: str) -> str:
    """The batch diff, exactly as reviewed (flags as in git-signoff)."""
    return repo.git(*DIFF_ARGS, base, head, "--").stdout


def fingerprint(base: str, head: str, diff: str, plan_rev: str) -> str:
    payload = json.dumps({"base": base, "head": head, "diff": diff, "plan_rev": plan_rev}, sort_keys=True)
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()
