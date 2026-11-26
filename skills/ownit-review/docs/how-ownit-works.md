# How OwnIt works

The one-page picture, for the engineer and for any agent asked "how does this
work?". The full design is `docs/FLOW.md` in the OwnIt repository; the exact
interfaces are `docs/CONTRACT.md`.

## The idea

An AI coding agent writes the code, one commit per plan step. A second agent
(the explainer) explains each commit. The engineer reads every commit, then
approves, patches or rejects it, in order. Only approved commits reach the
branch that becomes the pull request, so everything in the PR was read and
understood by a person.

## The three agents and the panel

| Who | Skill | Where it runs | What it does |
| --- | --- | --- | --- |
| Planner | `ownit-grill-me` | the Explainer chat | a short interview, then `plan.md` |
| Coder | `ownit-code` | a Claude Code terminal in the feature's worktree | one commit per step, fixes for patches and rejects |
| Explainer | `ownit-review` | the Explainer chat (a background Claude Code session) | explanations, walkthroughs, the pre-flight check, the signoff interview |
| Engineer | none | the OwnIt panel in VS Code | approves, patches, rejects, steers, attests |

Agents can never record a verdict, approve a plan, or attest: a Claude Code
hook (`ownit hook`) blocks `ownit verdict`, `ownit attest`, `ownit seed`
and `ownit profile --set` for them.

## Two branches

```
#0 ── #1 ── #2 ── #3 ── #4
       ▲                 ▲
       B                 A
   (approved)     (#2..#4 awaiting review)
```

- **A** (`ownit-work/<feature>`): everything the coder has committed. It has
  its own worktree. Never merged.
- **B** (`ownit/<feature>`): approved commits only. Becomes the PR.
- Approving a commit fast-forwards B to it. B is always an ancestor of A.
- **The window:** the coder may be at most `max_unverified` (default 2)
  unreviewed commits ahead of B. `ownit next` makes it wait beyond that.

## A feature, start to finish

1. **Start** (panel): `ownit start <feature>` creates A, B, the worktree and
   the shared dir.
2. **Plan** (grill-me): one open question about the codebase, a few about the
   feature, then the planner lists the risks and writes `plan.md` (steps `#0..#N`).
3. **Approve the plan** (engineer): `ownit seed` copies the plan into
   `scoping.md`. The coder and the explainer start.
4. **Code** (coder): `ownit next` → write and test the step → `ownit commit`.
5. **OwnIt** (explainer): each new commit gets an explanation with
   Acceptance, What could break, and Notes pinned to the diff lines.
6. **Review** (engineer): read every changed file, then Approve, Patch or
   Reject. Approve first runs the **pre-flight check** (see
   `pre-flight-check.md`).
7. **Sign off** (explainer + engineer): when every step is approved, a short
   signoff interview sized by the pre-flight misses.
8. **Attest** (engineer): `ownit attest` writes the attestation commit on B
   (a git-signoff GSA stamp), the git notes, pushes, and opens the PR.

Details of steps 6 to 8: `review-and-signoff.md`.

## The shared dir

Everything the agents share lives in `<git common dir>/ownit/<feature>/`
(`git rev-parse --git-common-dir` prints the first part). Only the core
(`ownit ...` commands) writes it; agents read it.

| File | What it holds |
| --- | --- |
| `plan.md` | the draft plan (grill-me) |
| `scoping.md` | the coder's only input: the Spec summary, the approved Plan, and the Open and Resolved entries (patches, rejects, steers) |
| `commits/<sha>.md` | each commit's explanation |
| `quiz/<sha>.json` | each commit's pre-flight check: rounds, answers, result |
| `quiz-log.md` | every pre-flight answer of the feature, as a page |
| `rejected/index.json` | what each reject dropped (the commits stay reachable) |

## Settings

Repository settings (`.ownit/config.json`, or the panel's Settings page):

| Key | Default | Meaning |
| --- | --- | --- |
| `integration_branch` | the remote's default | the PR's target branch |
| `max_unverified` | 2 | how far ahead of review the coder may get |
| `require_quiz` | true | Approve needs a passed pre-flight check |
| `quiz_questions` | 5 | questions in a commit's first pre-flight round (3-10) |
| `test_command` | guessed | what `ownit test` runs |
| `test_timeout` | 300 | seconds |
| `ponytail` | full | the coder's minimal-change mode: lite, full, ultra, off |

The setting names still say `quiz`: that is the pre-flight check's old name,
kept so existing repositories keep working.

VS Code settings (`ownit.*`): the models for the coder, the explainer and the
pre-flight questions, the engineer's profile, and how explanations are shown.

## Commands an agent can use to answer questions

- `ownit status --feature <f> --json`: where the feature is (pending
  commits, open entries, the window, done).
- `ownit show <sha> --feature <f> --json`: one commit's files, changed
  symbols, who uses them, tests, plan facts, explanation, verdict and
  pre-flight record.
- `ownit quiz-log --feature <f> --json`: every pre-flight answer.
- `ownit config --json`: the settings above.
