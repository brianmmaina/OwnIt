"""stdio MCP server (docs/CONTRACT.md section 3). No verdict tool.

Coder: plan_next (go / fix / waiting / done; waits while the window is full),
commit_step (checks the trailers and the window; records the commit on A).
Explain agent: next_commit (waits for the next commit in B..A without an
explanation), commit_get (diff, plan step, signals), explanation_put.
Neither moves B: only an approval does.

The waiting tools return "waiting" about once a minute so a call never hits
the harness's tool timeout; the skills say to call again.
"""

TOOLS = ("plan_next", "commit_step", "next_commit", "commit_get", "explanation_put")
WAIT_SECONDS = 60


def serve() -> int:
    raise NotImplementedError
