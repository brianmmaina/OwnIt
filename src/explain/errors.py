"""Exit codes and the single error type every command reports.

Where this fits: S0 salvage. Every module raises ExplainError; cli.main turns
it into the exit code and the {"ok": false} JSON of docs/CONTRACT.md section 4.
"""

from datetime import datetime, timezone

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_STALE = 3  # window full, stale fingerprint, moved branch
EXIT_PROFILE = 5
EXIT_GIT = 6
EXIT_MODEL = 8  # model API failure (new in Explain)


# --- salvaged: jerrylin96/git-signoff skills/git-signoff/attest.py lines 208-217 @ c892880 (AttestError renamed ExplainError) ---
class ExplainError(Exception):
    """Every failure the helper reports: an exit code and a message."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
# --- end salvaged skills/git-signoff/attest.py 208-217 ---
