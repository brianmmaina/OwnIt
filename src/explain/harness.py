"""Harness adapters: find the agent session transcript (used for field-study logs)."""

import os
import subprocess
from typing import Mapping, Protocol


# --- salvaged: jerrylin96/git-signoff skills/git-signoff/attest.py lines 258-423 @ c892880 (env override renamed EXPLAIN_TRANSCRIPT_FILE; Antigravity and Codex adapters dropped) ---
class TranscriptProvider(Protocol):
    """Minimal interface for transcript discovery across AI agent runtimes."""

    harness_id: str

    def resolve_conversation_id(self) -> str | None: ...

    def fetch_transcript_bytes(self) -> bytes | None: ...

    def describe_path(self) -> str | None: ...


def _slug(path: str) -> str:
    return path.replace("/", "-")


def _read_bytes(path: str | None) -> bytes | None:
    if not path:
        return None
    try:
        with open(os.path.expanduser(path), "rb") as f:
            return f.read()
    except OSError:
        return None


class GenericFileAdapter:
    """Explicit transcript override via EXPLAIN_TRANSCRIPT_FILE (§3.2)."""

    harness_id = "generic-file"

    def __init__(self, path: str, conversation_id: str | None = None):
        self.path = path
        self.conversation_id = conversation_id

    def resolve_conversation_id(self) -> str | None:
        return self.conversation_id

    def describe_path(self) -> str | None:
        return os.path.expanduser(self.path)

    def fetch_transcript_bytes(self) -> bytes | None:
        return _read_bytes(self.path)


class ClaudeCodeAdapter:
    """Claude Code harness (§3.2) with linked-worktree fallback.

    Session transcripts are keyed to the primary repository root slug. Inside a
    linked worktree (or a subdirectory of the main worktree) the cwd slug
    misses, so fall back to the primary root via `git rev-parse
    --git-common-dir`, anchored to the injected cwd rather than the process cwd.
    """

    harness_id = "claude-code"

    def __init__(self, session_id: str, cwd: str | None = None, home: str | None = None):
        self.session_id = session_id
        self.cwd = os.path.abspath(cwd or os.getcwd())
        self.home = home or os.path.expanduser("~")

    def resolve_conversation_id(self) -> str | None:
        return self.session_id

    def _transcript_path(self, root: str) -> str:
        return os.path.join(self.home, ".claude", "projects", _slug(root), f"{self.session_id}.jsonl")

    def describe_path(self) -> str | None:
        path = self._transcript_path(self.cwd)
        if os.path.exists(path):
            return path
        try:
            git_dir = subprocess.check_output(
                ["git", "rev-parse", "--git-common-dir"], text=True, stderr=subprocess.DEVNULL, cwd=self.cwd
            ).strip()
        except Exception:
            return path
        main_root = os.path.abspath(os.path.join(self.cwd, git_dir, os.pardir))
        return self._transcript_path(main_root)

    def fetch_transcript_bytes(self) -> bytes | None:
        return _read_bytes(self.describe_path())


def resolve_adapter(
    env: Mapping[str, str] | None = None,
    cwd: str | None = None,
    home: str | None = None,
) -> TranscriptProvider | None:
    """Resolve the active harness adapter, or None when no harness is detected.

    Resolution order: EXPLAIN_TRANSCRIPT_FILE → CLAUDE_CODE_SESSION_ID (gsa-core §3.2). Explain runs its agents in
    Claude Code only; git-signoff's Antigravity and Codex adapters were dropped.
    """
    env = os.environ if env is None else env
    override = env.get("EXPLAIN_TRANSCRIPT_FILE", "").strip()
    cc_cid = env.get("CLAUDE_CODE_SESSION_ID", "").strip()

    if override:
        return GenericFileAdapter(override, conversation_id=cc_cid or None)
    if cc_cid:
        return ClaudeCodeAdapter(cc_cid, cwd=cwd, home=home)
    return None
# --- end salvaged skills/git-signoff/attest.py 258-423 ---
