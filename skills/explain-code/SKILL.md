---
name: explain-code
description: Implement plan.md one step per commit through the explain MCP tools, honoring WAIT and the inbox.
---

# explain-code

TODO (sprint 3): before each step call `plan_next`; on `WAIT`, stop or take an
independent step it offers; one step = one commit with an `Explain-Step: #n` trailer; then
`commit_step`; read `inbox` between steps; never run `explain verdict`.
