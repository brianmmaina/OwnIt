"""The attestation commit and its note (docs/FLOW.md card 9).

Follows git-signoff: the attestation commit's tree equals its parent's, so the
PR diff is exactly the feature code. Its message carries the stamp as trailers;
a note on refs/notes/explain carries the full record (plan, final scoping.md,
every commit's explanation and verdict, interview summary).

Pattern to follow for the commit: commit-tree + --force-with-lease push in
git-signoff's _commit_target (attest.py lines 1802-1866 @ c892880). gitops
already holds the salvaged note helpers, push_notes and the rollback.
"""

STAMP_TRAILERS = ("Explain-Attested-By", "Explain-Plan", "Explain-Commits", "Explain-Interview")


def preconditions(repo_root: str, feature: str) -> list[str]:
    """What still blocks a recorded attestation: B != A (unreviewed commits),
    open scoping.md entries. [] means ready."""
    raise NotImplementedError


def attest(repo_root: str, feature: str, by: str, interview: str) -> dict:
    """Write the attestation commit on B and its note, then push both. Refuses
    while preconditions() is not empty. If the note fails after the commit is
    written, roll the commit back and report exactly what was undone."""
    raise NotImplementedError
