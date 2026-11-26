"""The window rule: at most N unreviewed commits ahead of B (FR-5, FR-6).

Unreviewed means a commit in B..A with no verdict yet: a patched commit stops
counting (its fix is on the way) and so does an approved one waiting behind a
patch. `ownit next` waits while the window is full; `ownit commit` refuses a
plan step past it but always accepts a fix (one with an OwnIt-Resolves
trailer), or the coder and B would wait on each other.

After a reject the coder writes no new step until the redo is approved: the
engineer said the work went wrong there, so nothing is built on top of it.
"""


def may_start_next(unreviewed: int, config: dict) -> bool:
    """True while fewer than max_unverified commits are unreviewed."""
    return unreviewed < int(config["max_unverified"])
