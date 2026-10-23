"""The window rule: at most N unverified batches (FR-5, FR-6).

Where this fits: S2 (Davide). Pure function over ledger.fold() state and config:
N is max_unverified_batches, or high_grade_window while a high batch is
unverified. `explain next` answers wait when it is False, `explain commit`
refuses, and `explain status` reports it. S3's plan_next and commit_step call
the same function.
"""

def may_start_next(state: dict, config: dict) -> tuple[bool, str | None]:
    """(True, None) or (False, <batch id it waits on>)."""
    raise NotImplementedError
