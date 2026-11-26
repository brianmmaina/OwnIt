"""Ported from git-signoff scripts/tests/test_attest_adapters.py @ c892880."""

import os
import sys

import pytest

from explain import harness as attest
from helpers import git, init_repo

ClaudeCodeAdapter = attest.ClaudeCodeAdapter
GenericFileAdapter = attest.GenericFileAdapter
resolve_adapter = attest.resolve_adapter


def _slug(p):
    return str(p).replace("/", "-")


def _plant_claude_transcript(home, root, sid, data=b'{"role":"user"}\n'):
    d = home / ".claude" / "projects" / _slug(root)
    d.mkdir(parents=True)
    (d / f"{sid}.jsonl").write_bytes(data)
    return data


def test_resolution_order_override_wins(tmp_path):
    f = tmp_path / "t.log"
    f.write_bytes(b"hello")
    env = {
        "EXPLAIN_TRANSCRIPT_FILE": str(f),
        "CLAUDE_CODE_SESSION_ID": "cc-1",
    }
    a = resolve_adapter(env)
    assert isinstance(a, GenericFileAdapter)
    assert a.harness_id == "generic-file"
    assert a.resolve_conversation_id() == "cc-1"
    assert a.fetch_transcript_bytes() == b"hello"


def test_resolution_claude_then_none(tmp_path):
    a = resolve_adapter({"CLAUDE_CODE_SESSION_ID": "cc-1"}, cwd=str(tmp_path), home=str(tmp_path))
    assert isinstance(a, ClaudeCodeAdapter)
    assert a.harness_id == "claude-code"
    assert resolve_adapter({}) is None
    assert resolve_adapter({"EXPLAIN_TRANSCRIPT_FILE": "  "}) is None  # whitespace stripped


def test_generic_missing_file_degrades_to_none(tmp_path):
    a = GenericFileAdapter(str(tmp_path / "nope.log"))
    assert a.fetch_transcript_bytes() is None
    assert a.resolve_conversation_id() is None


@pytest.mark.xfail(sys.platform == "win32", strict=True,
                   reason="salvaged Claude transcript slug assumes / separators; not yet Windows-safe")
def test_claude_primary_cwd_slug_hit(tmp_path):
    home, cwd = tmp_path / "home", tmp_path / "proj"
    cwd.mkdir()
    data = _plant_claude_transcript(home, cwd, "sid-1")
    a = ClaudeCodeAdapter("sid-1", cwd=str(cwd), home=str(home))
    assert a.fetch_transcript_bytes() == data


@pytest.mark.xfail(sys.platform == "win32", strict=True,
                   reason="salvaged Claude transcript slug assumes / separators; not yet Windows-safe")
def test_claude_linked_worktree_fallback(tmp_path):
    """cwd slug misses inside a linked worktree; --git-common-dir resolves primary root."""
    home = tmp_path / "home"
    main = init_repo(tmp_path / "main")
    git(main, "commit", "-q", "--allow-empty", "-m", "base")
    wt = tmp_path / "wt"
    git(main, "worktree", "add", "-q", str(wt))
    data = _plant_claude_transcript(home, main, "sid-2")
    a = ClaudeCodeAdapter("sid-2", cwd=str(wt), home=str(home))
    assert a.fetch_transcript_bytes() == data


@pytest.mark.xfail(sys.platform == "win32", strict=True,
                   reason="salvaged Claude transcript slug assumes / separators; not yet Windows-safe")
def test_claude_relative_git_common_dir_resolved_against_repo_cwd(tmp_path):
    """From a main-worktree subdirectory git returns a relative path (e.g. ../.git);
    it must be joined against the adapter's injected cwd, not the process cwd."""
    home = tmp_path / "home"
    main = init_repo(tmp_path / "main")
    git(main, "commit", "-q", "--allow-empty", "-m", "base")
    sub = main / "sub"
    sub.mkdir()
    data = _plant_claude_transcript(home, main, "sid-3")
    assert os.getcwd() != str(sub)  # process cwd differs from injected cwd
    a = ClaudeCodeAdapter("sid-3", cwd=str(sub), home=str(home))
    assert a.fetch_transcript_bytes() == data


def test_claude_outside_git_repo_degrades_to_none(tmp_path):
    cwd = tmp_path / "plain"
    cwd.mkdir()
    a = ClaudeCodeAdapter("sid-4", cwd=str(cwd), home=str(tmp_path / "home"))
    assert a.fetch_transcript_bytes() is None


