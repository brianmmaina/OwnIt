"""The explaining agent (FR-13, FR-14). Calls the Messages API with urllib
(NFR-1); the key comes from the environment only (NFR-6). The prompt is
skills/explain-review/SKILL.md.

Where this fits: S4. Reads one batch (diff, plan excerpt, checks) and writes an
explained event (overview + notes, e.g. a deviation for an out-of-plan edit).
The S5 panel shows those notes; `explain ask` calls answer().
"""

def explain_batch(batch: dict, plan_excerpt: str, model: str) -> dict:
    raise NotImplementedError


def answer(batch: dict, hunk_id: str, question: str, model: str) -> str:
    raise NotImplementedError
