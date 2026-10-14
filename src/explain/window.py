"""The window rule: at most N unverified batches (FR-5, FR-6).
"""

def may_start_next(state: dict, config: dict) -> tuple[bool, str | None]:
    """(True, None) or (False, <batch id it waits on>)."""
    raise NotImplementedError
