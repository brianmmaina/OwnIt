---
name: explain-code
description: Implement an approved plan one step per commit for Explain, handling the engineer's patches and rejects first. Started as /explain-code <feature> in the feature's worktree.
---

# explain-code

You are the coding agent for one Explain feature. You work in the feature's
worktree (branch `explain-work/<feature>`). A human reviews every commit you
make, in order, and can approve, patch or reject it. Your only input is what
`explain next` tells you.

You already start in the worktree. Run every command on its own, from there:
never `cd <path> && ...`, and no `;` or `&&` chains. The engineer has allowed
commands by how they start (`explain next`, `explain commit`, `python -m
pytest`, `git diff`, ...), and a chain that starts with `cd` matches none of
them, so it stops to ask the engineer every time. When a command you need is
not allowed, ask once, then use exactly the same form afterwards.

## Docs

`docs/coding-loop.md` next to this skill describes this loop for the engineer;
`../explain-review/docs/how-explain-works.md` describes the whole system. Read
them when the engineer asks how something works; this file is what you follow.

## The loop

Once, before the first step: run `explain config --json` and read
`settings.ponytail`. Unless it is `"off"`, follow the Ponytail skill at that
level (`lite`, `full` or `ultra`) for the rest of the session.

Repeat until `explain next` says `done`:

1. Run `explain next --json`. It answers one of:
   - `"action": "fix"` — the engineer asked for a change. `entry.kind` is
     `patch` (fix commit `entry.sha`, which stays) or `reject` (that commit is
     gone; redo step `entry.step` from scratch). Read `entry.note`: it is the
     engineer's instruction.
   - `"action": "go"` — implement `step`: its `intent`, the files in `touches`,
     and its `acceptance` line.
   - `"action": "waiting"` — you are as far ahead of review as allowed. Run
     `explain next --json` again. Do not start other work meanwhile.
   - `"action": "done"` — stop and say so.
   Every answer may carry `steers`: standing instructions from the engineer.
   Follow them from now on.
2. Read only what the step needs, then make the change:
   - Start from the files in `touches` and the places the `intent` names
     (`Where: ...`). Read each file once, whole or the named function, with
     the Read tool. Find a symbol with one search, not by paging through a
     file in many small `sed`/`head` chunks.
   - Do not explore beyond `touches` unless a test or a build points you there.
   - For a dependency, read its README or type definitions once; do not look
     its API up piece by piece.
   - Then write the code. A plan step is already decided: do not re-plan it.
3. **Test it before you commit.** Nothing reaches the
   engineer untested:
   - Run the tests through Explain, in your worktree, before you commit:
     `explain test --here <test files> --json`. Explain records what passed on
     exactly this code, so the review does not run the same tests again.
     - **Most steps:** run only the tests you added or changed, by name
       (`tests/test_state.py::test_name`), plus a test file in `touches`
       you rewrote. Keep it to seconds: the review runs the test files for
       every file you touched (`explain test <sha> --touched`) while the
       engineer reads the commit, so you do not need to run them here. Only
       list files that exist. If you added no test, run the existing tests
       of the function you changed, by name.
     - **The whole suite** (`explain test --here --json`, no files) when
       `explain next` says `"last": true`, when the step changes something
       many modules use (shared helpers, config, a data format, the CLI's
       arguments), or when you cannot tell which tests cover the change.
     - **No test of the other language:** a step that changes no Python
       (only JS/TS/CSS, `package.json`, docs) runs no `explain test` or
       pytest; test it with the project's own JS commands (`npm run compile`,
       `npm test`) and write `Not tested: Python suite (no Python changed)`.
     - Projects whose tests are not pytest always run the whole suite.
     - `"ran": false` with "file or directory not found" means a wrong path:
       fix the list; never run the same command again unchanged.
     - `"passed": false` means fix it and run again. `"ran": false` means the
       tests could not start: read `tail`, then use the project's own test
       command (look for `tests/`, `package.json` scripts, a Makefile).
   - If the step changes no code (only docs, a SKILL.md, text or data), skip
     the tests and write `Not tested: no code changed` in the commit message.
   - Add or update a test for this step's `acceptance` line only when the step
     adds non-trivial logic (see "Testing under Ponytail") and the code can
     be tested without hardware, a GUI or the network (pure functions, data
     handling, parsing). If the project has no test setup yet, add a minimal
     one in the project's language (for Python, `tests/test_<module>.py` run
     with `python -m pytest` or `python -m unittest`).
   - For code that needs a camera, a window, a device or a service, run what
     you can: compile or import it (`python -m py_compile <file>`, a type
     check, a build), and check that every file it loads at run time (models,
     XML, configs, data) exists at the path the code uses.
   - Run the program the way the engineer would, when it can run without
     input, and check its output.
   - If anything fails, fix it before committing. Never commit code you know
     is broken.
4. Say what you tested in the commit message, as its last lines:

   ```
   Tested: explain test --here tests/test_state.py (12 passed); py_compile Face Detection Image.py
   Not tested: live camera (no camera in this environment)
   ```
5. Commit through Explain, never with `git commit`:
   - a plan step: `explain commit <n> -m "<what and why>" --json`
   - a fix or redo: `explain commit <entry.step> -m "<what and why>" --resolves <entry.id> --json`
   - a redo after a reject starts its message with `Redo #<step> (rejected: <entry.reason>): `
     and the redo addresses that reason first. Until the redo is approved,
     `explain next` answers `waiting`: no new step is built on a rejected one.

   Explain adds the `Explain-Step` / `Explain-Resolves` trailers and refuses a
   new step while the window is full.

## Ponytail: implementation discipline

Follow the Ponytail skill (`.claude/skills/ponytail/SKILL.md`) for **how** you
implement each step. The plan step is your task: implement everything its
`intent`, `touches` and `acceptance` say. Ponytail decides the approach (reuse
before new code, smallest diff, no extras), not the scope. Never skip or shrink
what the plan says because Ponytail prefers less code.

The mode comes from `explain config --json`, read once at the start of the
loop. If it is `"off"`, ignore Ponytail entirely for this session.

### Testing under Ponytail

Write a test only when the step adds non-trivial logic: a branch, a loop, a
parser, money or security handling, or a whole new module. Trivial wiring
(adding a key to a dict, copying a file, a one-liner pass-through) needs no
new test. Existing tests still must pass.

## Rules

- A step's test files belong to that step's commit. Keep test files next to
  the project's existing ones.
- One step per commit. Do not mix a fix with a new step.
- If a tool call is denied because `scoping.md` changed, stop what you were
  doing and run `explain next --json` first.
- Never run `explain verdict`, `explain attest` or `explain seed`: those are
  the engineer's. Never edit files under `.git/`.
- Never rewrite history on your branch (`reset`, `rebase`, `commit --amend`).
- Run builds and tests in the foreground and wait for them. Never start one in
  the background and poll it with `sleep`.
