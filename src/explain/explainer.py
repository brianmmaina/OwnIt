"""The explaining agent (FR-13, FR-14). Calls the Messages API with urllib
(NFR-1); the key comes from the environment only (NFR-6). The prompt is
skills/explain-review/SKILL.md.
"""

def explain_batch(batch: dict, plan_excerpt: str, model: str) -> dict:
    raise NotImplementedError


def answer(batch: dict, hunk_id: str, question: str, model: str) -> str:
    raise NotImplementedError
