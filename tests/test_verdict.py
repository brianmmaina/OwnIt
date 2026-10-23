"""Verdicts bound to a fingerprint (FR-8 to FR-12, docs/CONTRACT.md section 2)."""

import pytest

from explain import gitops, ledger, verdict
from explain.errors import EXIT_STALE, EXIT_USAGE, ExplainError
from helpers import git, init_repo


def closed(batch: str, steps: list[int], fingerprint: str, session: str = "tags") -> dict:
    return {"type": "batch_closed", "session": session, "batch": batch, "steps": steps, "base": "b", "head": "h",
            "plan_rev": "sha256:a", "fingerprint": fingerprint, "grade": "normal", "triggers": []}


@pytest.fixture
def repo(tmp_path):
    """A repo whose ledger has B1 and B2 closed and unverified in session tags."""
    path = init_repo(tmp_path / "repo")
    git(path, "commit", "-q", "--allow-empty", "-m", "base")
    common = gitops.git_common_dir(gitops.GitRepo(str(path)))
    ledger.append(common, {"type": "plan_revised", "session": "tags", "plan_rev": "sha256:a", "steps": [0, 1, 2, 3]})
    ledger.append(common, closed("B1", [0, 1], "sha256:f1"))
    ledger.append(common, closed("B2", [2, 3], "sha256:f2"))
    return str(path), common


def state(common: str) -> dict:
    return ledger.fold(ledger.read(common), session="tags")


def refused(repo_root: str, *args, **kwargs) -> int:
    with pytest.raises(ExplainError) as info:
        verdict.record(repo_root, *args, **kwargs)
    return info.value.code


def test_verify_with_current_fingerprint(repo):
    """FR-8: the verdict is written with the reviewer from git config, and B1 leaves the window."""
    root, common = repo
    event = verdict.record(root, "tags", "B1", "sha256:f1", "verify")
    assert event == {"type": "verdict", "session": "tags", "batch": "B1", "fingerprint": "sha256:f1",
                     "action": "verify", "by": "tester@example.com", "note": ""}
    assert ledger.read(common)[-1]["type"] == "verdict"
    assert state(common)["unverified"] == ["B2"]


def test_stale_fingerprint_is_refused_and_not_written(repo):
    """S2 card: a stale fingerprint exits 3, and the message does not give away the current one."""
    root, common = repo
    before = len(ledger.read(common))
    with pytest.raises(ExplainError) as info:
        verdict.record(root, "tags", "B1", "sha256:old", "verify")
    assert info.value.code == EXIT_STALE
    assert "sha256:f1" not in str(info.value)
    assert len(ledger.read(common)) == before


def test_patch_then_reclose_needs_the_new_fingerprint(repo):
    """FR-11: after a patch the batch closes again; only its new fingerprint can verify it."""
    root, common = repo
    verdict.record(root, "tags", "B1", "sha256:f1", "patch", note="split tags on commas")
    assert state(common)["unverified"] == ["B1", "B2"]
    ledger.append(common, closed("B1", [0, 1], "sha256:f1b"))
    assert refused(root, "tags", "B1", "sha256:f1", "verify") == EXIT_STALE
    verdict.record(root, "tags", "B1", "sha256:f1b", "verify")
    assert state(common)["batches"][0]["state"] == "verified"


def test_decided_batch_is_refused(repo):
    root, common = repo
    verdict.record(root, "tags", "B2", "sha256:f2", "reject", note="list --tag must match tags, not text")
    assert refused(root, "tags", "B2", "sha256:f2", "verify") == EXIT_STALE
    assert state(common)["inbox"][-1]["text"] == "list --tag must match tags, not text"


def test_unknown_action_or_batch_is_a_usage_error(repo):
    root, _ = repo
    assert refused(root, "tags", "B1", "sha256:f1", "approve") == EXIT_USAGE
    assert refused(root, "tags", "B9", "sha256:f1", "verify") == EXIT_USAGE


def test_batch_ids_are_per_session(repo):
    """Every worktree shares the ledger; B1 of another session is a different batch."""
    root, common = repo
    ledger.append(common, closed("B1", [0], "sha256:other", session="other"))
    assert refused(root, "tags", "B1", "sha256:other", "verify") == EXIT_STALE
    verdict.record(root, "other", "B1", "sha256:other", "verify")
    assert state(common)["unverified"] == ["B1", "B2"]


def test_reviewer_must_be_known(repo):
    root, _ = repo
    git(root, "config", "user.email", "")
    assert refused(root, "tags", "B1", "sha256:f1", "verify") == EXIT_USAGE
    assert verdict.record(root, "tags", "B1", "sha256:f1", "verify", by="me@lab")["by"] == "me@lab"
