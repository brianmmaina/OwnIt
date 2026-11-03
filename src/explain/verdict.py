"""Verdicts on one commit, in order (FR-8 to FR-12; docs/FLOW.md card 7).

Binding idea from git-signoff's approval marker (attest.py 1616-1657):
a decision only counts for the exact state it names. Here that state is the
commit sha. Only the CLI records verdicts; there is no MCP tool for it, and the
PreToolUse hook denies `explain verdict` from an agent.

B holds approved commits only, so approving is what moves B.

- approve: the commit must be the next unreviewed one in B..A. Fast-forwards
  B to it, unless an earlier patched commit is still waiting for its fix;
  approving a fix resolves its scoping.md entry and lets B jump to it.
- patch: adds a patch entry to scoping.md. B stays where it is.
- reject: adds a reject entry, then resets A to B.
"""

ACTIONS = ("approve", "patch", "reject")


def record(repo_root: str, feature: str, sha: str, action: str, by: str, note: str = "") -> dict:
    """Write the verdict into commits/<sha>.md and apply it. EXIT_STALE when
    sha is not the next commit to review; EXIT_USAGE for an unknown action or
    a patch / reject without a note."""
    raise NotImplementedError
