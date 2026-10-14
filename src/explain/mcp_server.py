"""stdio MCP server: plan_next, commit_step, inbox, batch_get (no verdict tool).
"""

TOOLS = ("plan_next", "commit_step", "inbox", "batch_get")


def serve() -> int:
    raise NotImplementedError
