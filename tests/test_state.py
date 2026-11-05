"""Per-feature refs and the shared dir (docs/FLOW.md "State")."""

import os

import pytest

from explain import commits, state, window
from explain.errors import EXIT_STALE, EXIT_USAGE, ExplainError
from explain.gitops import GitRepo
from helpers import commit_file, git


def test_names():
    assert state.branch_b("tags") == "explain/tags"
    assert state.branch_a("tags") == "explain-work/tags"


@pytest.mark.parametrize("bad", ["", "Tags", "a/b", "-x", "has space"])
def test_bad_feature_names_are_refused(bad):
    with pytest.raises(ExplainError) as info:
        state.branch_b(bad)
    assert info.value.code == EXIT_USAGE


def test_a_and_b_can_coexist(scratch_repo):
    """A cannot live under B's name: git keeps refs as paths."""
    git(scratch_repo, "branch", state.branch_b("tags"))
    git(scratch_repo, "branch", state.branch_a("tags"))


def test_shared_dir_is_in_the_common_dir(scratch_repo):
    repo = GitRepo(str(scratch_repo))
    assert state.shared_dir(repo, "tags") == os.path.join(str(scratch_repo), ".git", "explain", "tags")
    assert commits._path(repo, "tags", "abc").endswith(os.path.join("explain", "tags", "commits", "abc.md"))


def test_refs_of_an_unstarted_feature(scratch_repo):
    with pytest.raises(ExplainError) as info:
        state.refs(GitRepo(str(scratch_repo)), "tags")
    assert info.value.code == EXIT_USAGE


def test_refs_reads_both(scratch_repo):
    repo = GitRepo(str(scratch_repo))
    head = repo.out("rev-parse", "HEAD")
    git(scratch_repo, "branch", state.branch_b("tags"))
    git(scratch_repo, "branch", state.branch_a("tags"))
    assert state.refs(repo, "tags") == {"b": head, "a": head}


def test_move_ref_is_compare_and_swap(scratch_repo):
    repo = GitRepo(str(scratch_repo))
    first = repo.out("rev-parse", "HEAD")
    second = commit_file(scratch_repo, "more.txt", "more\n", "more")
    ref = f"refs/heads/{state.branch_b('tags')}"
    git(scratch_repo, "update-ref", ref, first)
    state.move_ref(repo, ref, second, first)
    assert repo.out("rev-parse", ref) == second
    with pytest.raises(ExplainError) as info:
        state.move_ref(repo, ref, first, first)  # it no longer points at first
    assert info.value.code == EXIT_STALE
    assert repo.out("rev-parse", ref) == second


def test_window():
    config = {"max_unverified": 2}
    assert window.may_start_next(0, config)
    assert window.may_start_next(1, config)
    assert not window.may_start_next(2, config)
