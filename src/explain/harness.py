"""Harness adapters: find the agent session transcript (used for field-study logs).

Where this fits: S0 salvage, used by the opt-in logs (S7, FR-18) and the S8
pilot. Not on the S2 path.
"""

import glob
import os
import subprocess
from typing import Mapping, Protocol


# --- salvaged: jerrylin96/git-signoff skills/git-signoff/attest.py lines 258-423 @ c892880 (env override renamed EXPLAIN_TRANSCRIPT_FILE) ---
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


class AntigravityAdapter:
    """Antigravity CLI harness (§3.2)."""

    harness_id = "antigravity-cli"

    def __init__(self, conversation_id: str, home: str | None = None):
        self.conversation_id = conversation_id
        self.home = home or os.path.expanduser("~")

    def resolve_conversation_id(self) -> str | None:
        return self.conversation_id

    def describe_path(self) -> str | None:
        return os.path.join(
            self.home,
            ".gemini",
            "antigravity-cli",
            "brain",
            self.conversation_id,
            ".system_generated",
            "logs",
            "transcript.jsonl",
        )

    def fetch_transcript_bytes(self) -> bytes | None:
        return _read_bytes(self.describe_path())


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


class CodexAdapter:
    """ChatGPT Codex CLI harness: newest `$CODEX_HOME/sessions/**/rollout-*-<sid>.jsonl`."""

    harness_id = "codex-cli"

    def __init__(self, session_id: str, codex_home: str | None = None, home: str | None = None):
        self.session_id = session_id
        base = codex_home or os.path.join(home or os.path.expanduser("~"), ".codex")
        self.sessions_dir = os.path.join(base, "sessions")

    def resolve_conversation_id(self) -> str | None:
        return self.session_id

    def describe_path(self) -> str | None:
        escaped_sid = glob.escape(self.session_id)
        pattern = os.path.join(glob.escape(self.sessions_dir), "**", f"rollout-*-{escaped_sid}.jsonl")
        try:
            matches = glob.glob(pattern, recursive=True)
            if not matches:
                return None
            return max(matches, key=lambda p: (os.path.getmtime(p), p))
        except OSError:
            return None

    def fetch_transcript_bytes(self) -> bytes | None:
        return _read_bytes(self.describe_path())


def resolve_adapter(
    env: Mapping[str, str] | None = None,
    cwd: str | None = None,
    home: str | None = None,
) -> TranscriptProvider | None:
    """Resolve the active harness adapter, or None when no harness is detected.

    Resolution order: EXPLAIN_TRANSCRIPT_FILE → ANTIGRAVITY_CONVERSATION_ID →
    CLAUDE_CODE_SESSION_ID → CODEX_SESSION_ID (gsa-core §3.2; the matrix is
    informative and adapter-owned).
    """
    env = os.environ if env is None else env
    override = env.get("EXPLAIN_TRANSCRIPT_FILE", "").strip()
    ag_cid = env.get("ANTIGRAVITY_CONVERSATION_ID", "").strip()
    cc_cid = env.get("CLAUDE_CODE_SESSION_ID", "").strip()
    codex_sid = env.get("CODEX_SESSION_ID", "").strip()

    if override:
        return GenericFileAdapter(override, conversation_id=ag_cid or cc_cid or codex_sid or None)
    if ag_cid:
        return AntigravityAdapter(ag_cid, home=home)
    if cc_cid:
        return ClaudeCodeAdapter(cc_cid, cwd=cwd, home=home)
    if codex_sid:
        return CodexAdapter(codex_sid, codex_home=env.get("CODEX_HOME", "").strip() or None, home=home)
    return None
# --- end salvaged skills/git-signoff/attest.py 258-423 ---
