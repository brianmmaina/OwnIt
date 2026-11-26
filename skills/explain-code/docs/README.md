# explain-code

The coder: an interactive Claude Code session in a terminal, working in the
feature's own worktree (branch `explain-work/<feature>`). The instructions it
follows are in `../SKILL.md`; these docs are for reading, by people and by
agents asked how the coding loop works.

**What it does:** implements the approved plan one step per commit, and fixes
or redoes commits the engineer patched or rejected, before any new step.

**What it never does:** run `git commit` (it commits through `explain commit`),
rewrite history, approve or attest, or edit files under `.git/`.

**Docs**

| File | Read it for |
| --- | --- |
| [coding-loop.md](coding-loop.md) | `explain next` and `explain commit`, the window, testing, trailers, how feedback reaches the coder |
| [../../explain-review/docs/how-explain-works.md](../../explain-review/docs/how-explain-works.md) | the whole system on one page |
| [../../ponytail/docs/README.md](../../ponytail/docs/README.md) | Ponytail, the minimal-change mode the coder follows |
