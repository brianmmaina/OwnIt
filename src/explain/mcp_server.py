"""stdio MCP server: plan_next, commit_step, inbox, batch_get (no verdict tool).

Where this fits: S3. The same core functions as the S2 CLI (window, fold,
batch close), exposed to the coding agent (explain-code skill) and the
explainer (batch_get), per docs/CONTRACT.md section 3.
"""

TOOLS = ("plan_next", "commit_step", "inbox", "batch_get")


def serve() -> int:
    raise NotImplementedError
