# The coding loop

The coder's only input is `scoping.md`, read through `explain next`.

## next → code → test → commit

1. `explain next --json` answers one of:
   - `fix`: the engineer patched or rejected a commit. The entry's note is the
     instruction. Fixes always come before new steps.
   - `go`: implement the next plan step (`intent`, `touches`, `acceptance`).
   - `waiting`: the coder is as far ahead of review as allowed, or a redo
     after a reject awaits approval. It runs `explain next` again.
   - `done`: every step is committed and nothing is open.
   Any answer may carry `steers`: standing instructions from the engineer.
2. Write the change, reading only what the step needs.
3. Test it: `explain test --here <test files> --json` records what passed on
   exactly this code. The whole suite runs on the last step, or when the step
   changes something many modules use. Code that needs hardware or a service is
   at least compiled or imported.
4. Commit with `explain commit <n> -m "..." --json` (a fix or redo adds
   `--resolves <entry id>`). The message ends with `Tested:` and `Not tested:`
   lines.

## Trailers

`explain commit` adds them; the coder never writes them by hand.

```
Explain-Step: #3
Explain-Resolves: S3
```

A redo after a reject starts its message with `Redo #3 (rejected: <reason>): `.

## The window

The coder may be at most `max_unverified` (default 2) commits with no verdict
ahead of the approved branch B. A patched commit stops counting (its fix is on
the way). After a reject the coder redoes the step, then waits until the redo
is approved. `explain commit` refuses a new step while the window is full; a
fix is always allowed.

## How feedback reaches the coder

The engineer's patches, rejects and steers are written to `scoping.md` by the
core. A Claude Code hook (`explain hook`) checks the file's hash before each of
the coder's tool calls; when it changed, it denies that call and says what
changed, and the coder runs `explain next` first.

## Ponytail

Unless `ponytail` is `off` in `explain config`, the coder follows the Ponytail
skill at that level (lite, full, ultra) for **how** it implements a step: reuse
before new code, smallest diff. Ponytail never shrinks what the plan asks for.
