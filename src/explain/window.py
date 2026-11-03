"""The window rule: at most N unreviewed commits (FR-5, FR-6).

Unreviewed means B..A (state.refs): B holds approved commits only. plan_next
waits while the window is full; commit_step refuses a plan step past it but
always accepts a fix commit (one with an Explain-Resolves trailer), or the
coder and B would wait on each other.
"""


def may_start_next(unreviewed: int, config: dict) -> bool:
    """True while fewer than max_unverified commits are unreviewed."""
    return unreviewed < int(config["max_unverified"])
