"""Local checks per batch: lint and test-impact selection (FR-15).

Where this fits: S4. Runs after a batch closes and writes checks_ran; batch_get
(S3) includes the results for the explainer.
"""

def run(repo_root: str, base: str, head: str) -> list[dict]:
    raise NotImplementedError
