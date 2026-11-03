---
name: explain-code
description: Implement plan.md one step per commit through the explain MCP tools, handling patches and rejects from scoping.md first.
---

# explain-code

TODO (MVP1): started as `/explain-code <feature>` in the A worktree. Loop:
call `plan_next`; on `go`, implement that step as one commit with an
`Explain-Step: #n` trailer; on `fix`, address the open scoping.md entry as one
commit with `Explain-Step: #n` and `Explain-Resolves: S<k>` (for a reject,
redo the step from the reset point); on `waiting`, call `plan_next` again; on
`done`, stop. After each commit call `commit_step`. When a tool call is denied
because scoping.md changed, read the change in the reason before anything
else. Never run `explain verdict`, `explain seed` or `explain attest`.
