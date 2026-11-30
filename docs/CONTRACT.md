# Contract v5

The interface between the core, the agents (MCP), the VS Code extension (CLI + shared dir) and the skills.
Any breaking change bumps `CONTRACT_VERSION` in `src/ownit/__init__.py`. Adding an optional field is not breaking;
renaming, removing or changing the meaning of one is. The extension refuses to run when
`ownit --version --json` reports a contract it does not know (NFR-8).

v5 closes gaps an adversarial review found; no field is renamed or removed, but four commands now refuse or
report differently, which is a change of meaning:

- `ownit quiz --result pass` is refused (`EXIT_USAGE`) when the attempt's last recorded round is below 80%.
- `ownit test <sha>` reuses the coder's `--here` run only when it ran the whole suite (no `scope`); `ran` is false
  only when the runner itself is missing or found no test, never because a failing run printed "Cannot find module".
  Tests run with `PYTHONPATH` starting at the tested folder (and its `src/`).
- The engineer's commands (`verdict`, `attest`, `discard`, `allow`, `seed`, `profile --set`, `config --set`) are
  refused (`EXIT_STALE`) when run from inside the coder's worktree, and the hook denies them however `ownit` is
  spelled (`ownit --json verdict`, a quoted name, `python -m ownit.cli`). `config --set` is new on that list.
- A reject keeps the coder's uncommitted work as a commit (`wip` in the result) and leaves A's worktree clean.

v4 renames the product from Explain to OwnIt, with nothing else changed: the CLI is `ownit`, the Python package
`ownit`, the config dir `.ownit/`, the shared dir `<git-common-dir>/ownit/`, the refs `refs/notes/ownit`,
`refs/ownit/…` and `ownit-work/<feature>`, the trailers `OwnIt-Step`/`OwnIt-Resolves`/`OwnIt-Plan`/…, the env vars
`OWNIT_*`, the skills `ownit-*` and the extension's ids `ownit.*`. `ownit init` moves a repository set up by Explain
(`.explain/`, its hook, allow rules, skills and `refs/notes/explain`); features started under Explain are not
moved, so finish or discard them first.

v2 replaces the ledger with refs and a shared dir, and batches with single commits. The design behind it is
`docs/FLOW.md`. In MVP1 both agents use the CLI (section 4) from Bash; the MCP tools (section 3) come later.

Config keys (`.ownit/config.json`, `ownit config --set`): `integration_branch`, `max_unverified`, `require_quiz`, `test_command`, `test_timeout`, `quiz_questions` (true/false questions in a commit's first quiz round, 3-10, default 5). The approval quiz is called the **pre-flight check** in everything the engineer reads; command, record and key names keep `quiz`.

v3 adds what the panel draws: `status` reports the whole history, rejected commits, `done` and the interview;
`ownit show` reports one commit's impact; `ownit interview` records the signoff summary, and `attest` reads it
when `--summary` is left out. Explanations end with `## What could break` and `## Notes`.

Additions within v3 (optional, not breaking): the Start flow's `features` and `profile`; grill-me hands its spec
summary and draft plan to the core with `spec` and `plan save`, and the panel reads the draft with `plan show`;
`seed` also copies the spec summary into an optional `## Spec` section of `scoping.md`. `seed` is the engineer's
Gate 2 approval, so the hook now denies it (and `profile --set`) to agents.

## 1. plan.md

`plan.md` lives in the feature's shared dir (section 2). Grill-me writes it; `ownit plan check <path>` validates
it; `ownit seed` copies the approved plan into `scoping.md`.

```markdown
# Plan: Tags for notes

Optional free text before the first step is ignored by the parser.

## #0 Add tags to the Note model
- intent: notes can carry labels the user filters by later
- touches: notes/model.py, tests/test_model.py
- acceptance: Note(tags=[" Work", "work"]) stores ["work"]; old notes default to []

## #1 Accept --tag on `notes add`
- intent: users attach tags when they write a note
- touches: notes/cli.py, tests/test_cli.py
- acceptance: `notes add "x" --tag a,b` stores tags ["a", "b"]
- depends-on: #0
```

**Grammar.**

- A step starts with a level-2 heading `## #<n> <title>`. `<n>` is a decimal integer, `<title>` is non-empty.
- Step numbers start at `#0` and go up by one in file order. A gap or a duplicate is an error.
- The lines after a heading are `- <key>: <value>` fields, until the next step heading. Blank lines are allowed.
  Any other non-blank line inside a step is an error, so stray prose doesn't get silently dropped.
- Keys are case-sensitive. Each key appears at most once per step.

| Key | Required | Value | Parsed as (`ownit.plan.Step`) |
| --- | --- | --- | --- |
| `intent` | yes | one line: why the step exists | `intent: str` |
| `touches` | no | comma-separated repo-relative paths | `touches: list[str]` |
| `acceptance` | no | one line: how a reviewer knows it works | `acceptance: str` |
| `depends-on` | no | comma-separated `#n` | `depends_on: list[int]` |
| `risk` | no | one of the risk values below | `risk: str \| None` |

**Risk values** flag a step that deserves a closer look. The core only checks the value and passes it on
(`plan check`, `plan show`, `next`); the panel tags the step with it, and the ownit-review skill sizes a commit
whose step has a `risk` as large (it gets a walkthrough check question).

| `risk` | For a step that touches |
| --- | --- |
| `auth` | authentication, authorization, permissions, secrets or cryptography |
| `schema` | database schemas, migrations or a storage format |
| `public-api` | a public API or an exported interface contract |
| `science` | scientific computation, numerical methods or physical constants |
| `blast-radius` | more than 5 files or 200 lines of executable code |

**Validation errors** (`OwnItError(EXIT_USAGE)`, exit 2). The message names the step and the problem:

- no steps; a heading that doesn't match `## #<n> <title>`; numbering that doesn't run `#0, #1, …`
- a missing `intent`; an unknown key; a repeated key; an unknown `risk` value
- `depends-on` naming a step that doesn't exist or the step itself; a dependency cycle

**Revision.** `plan.revision(text)` returns `"sha256:" + sha256(text)`. The text is first encoded as UTF-8, and
CRLF and CR line endings are converted to LF. So the same plan has the same revision on every OS.
Any other edit, even whitespace, is a new revision. The attestation commit records it in `OwnIt-Plan`.

## 2. State

Per feature `<f>` (lower case, `[a-z0-9][a-z0-9._-]*`), all names from `ownit.state`:

| Name | Ref | Meaning |
| --- | --- | --- |
| B | `refs/heads/ownit/<f>` | approved commits only; becomes the PR |
| A | `refs/heads/ownit-work/<f>` | commits the coder has written |

B is an ancestor of A. Commits awaiting review are those in `B..A`, and they are reviewed oldest first. After
each verdict B moves forward over every commit that is approved, or patched with its entry resolved, and stops at
the first that is neither. A reject resets A to the rejected commit's parent: what came after it was unreviewed.
Ref moves are compare-and-swap (`git update-ref <ref> <new> <old>`); a ref that moved fails with `EXIT_STALE`.

**Shared dir.** `<git-common-dir>/ownit/<f>/`, shared by every worktree. Only the core writes there, under
`<shared>/ownit.lock` (`ownit.lock.locked`).

```
target               "<target branch> <base sha>", written by start
spec.md              the engineer's confirmed spec summary (grill-me Gate 1), from `ownit spec`
plan.md              the draft plan from `ownit plan save`, approved at Gate 2 (`ownit seed`)
scoping.md           the coder's only input
commits/<sha>.md     explanation and verdict for one commit
seen                 hash of scoping.md the coder last read
interview.md         the explainer's signoff summary, from `ownit interview`
coder.json           {"message", "t", "tool", "command"} while the coder waits on the engineer (`ownit hook`)
coder-last.json      the coder's latest tool call (`ownit hook`), named in coder.json
rejected/index.json  reject entry → the shas it dropped (each kept by refs/ownit/rejected/<f>/<sha>)
tests/<sha>.json     `ownit test` at that commit: {ran, passed, exit_code, command, tail, seconds, t, reused?, scope?, touched?, skipped?}; ran false: could not run
tests/tree-<tree>.json  `ownit test --here` in A's worktree, keyed by the tree the commit will have: the record above + base_command
work/                worktree for A
```

**Per repository.** `<git-common-dir>/ownit/engineer.md`: what the explain agent learned about the engineer,
across features, one line each, newest last, at most 60: `- <solid|shaky|misconception> (<feature>, <date>): <text>`.

**scoping.md.**

```markdown
# Scoping: <plan title>

## Spec

<spec.md, verbatim; the section is left out when the feature was seeded without one>

## Plan

<the approved plan.md, verbatim>

## Open

### S3 patch #3 abc1234 (bmmaina@bu.edu)
<note>

### S4 steer (bmmaina@bu.edu)
<note>

## Resolved

### S1 reject #2 def5678 [approach] (bmmaina@bu.edu) -> 9ab0cde
<note>
```

Entry ids run `S1, S2, …` and are never reused. Kinds are `patch`, `reject` (both name the step and commit) and
`steer`. An entry moves to Resolved when a commit naming it in `OwnIt-Resolves` is approved; approving a fix to
a fix resolves both. Steers stay open: they are standing instructions. A note line may not start with `#`.

**commits/<sha>.md.**

```markdown
# Commit 3b248a5 (step #1)

## Explanation

<from `ownit explanation`, or _not explained yet_; ends with `## What could break` and
`## Notes`, one `- <path>:<line>: <text>` per changed hunk, which `ownit show` returns as `notes`>

## Verdict

patch by bmmaina@bu.edu 2026-11-03T10:24:00Z -> S1
```

The verdict line (`<action> by <email> <utc>[ -> S<n>]`, or `_awaiting review_`) is the only machine-read part.

**Trailers** on every coder commit (`ownit commit` writes them):

```
OwnIt-Step: #3
OwnIt-Resolves: S3        (fix and redo commits only)
```

## 3. MCP tools (`ownit mcp`, stdio) *(later)*

Not in MVP1: the agents call the CLI in section 4. This is the intended shape once they move to MCP.

Every tool returns one JSON object as text content. Refusals are normal results with `ok: false`, not MCP errors.
A waiting tool returns `{"ok": true, "action": "waiting"}` after about 60 s so a call never hits the harness's tool
timeout; the skill calls it again.

**`plan_next()`**, coder, before each step. Open patches and rejects come before new steps:

```json
{"ok": true, "action": "go", "step": {"number": 4, "title": "…", "intent": "…", "touches": ["…"], "acceptance": "…", "depends_on": [0], "risk": "schema"}}
{"ok": true, "action": "fix", "entry": {"id": "S3", "kind": "patch", "step": 3, "sha": "<sha>", "by": "…", "note": "…"}}
{"ok": true, "action": "waiting", "reason": "2 unreviewed commits (max 2)"}
{"ok": true, "action": "done"}
```

**`commit_step(step)`**, coder, after committing on A. Checks the trailers and the window. A fix commit is
accepted with a full window. It never moves B.

```json
{"ok": true, "step": 4, "commit": "<sha>"}
{"ok": false, "code": 3, "reason": "HEAD commit has no `OwnIt-Step: #5` trailer"}
```

**`next_commit()`**, explain agent. Waits for the next commit in `B..A` that has no explanation yet.

```json
{"ok": true, "action": "explain", "commit": "<sha>"}
{"ok": true, "action": "waiting"}
```

**`commit_get(sha)`**, explain agent:

```json
{"ok": true, "commit": "<sha>", "step": {"number": 4, "…": "…"}, "resolves": "S3", "diff": "diff --git …", "grade": "normal", "triggers": []}
```

**`explanation_put(sha, text)`**, explain agent. Writes the explanation into `commits/<sha>.md`.

There is no verdict tool. The `PreToolUse` hook (`ownit hook`) denies an agent's shell command running
`ownit verdict`.

## 4. CLI `--json`

Every command accepts `--json`. With `--json`, stdout carries exactly one JSON object, and messages go to stderr.
Commands that act on a feature take `--feature <f>`, defaulting to the current branch when it is A or B.

**Success** has `"ok": true` plus the command's fields.

**Failure** prints this object on stdout:

```json
{"ok": false, "code": 3, "error": "refs/heads/ownit/tags moved since it was read; re-read and retry"}
```

The process exits with that `code`.

| Exit | Name (`errors.py`) | Meaning |
| --- | --- | --- |
| 0 | `EXIT_OK` | success |
| 2 | `EXIT_USAGE` | bad arguments, invalid `plan.md`, malformed config, unknown feature |
| 3 | `EXIT_STALE` | refused: window full, not the next commit to review, moved ref, lock timeout |
| 5 | `EXIT_PROFILE` | domain profile missing or unreadable |
| 6 | `EXIT_GIT` | git command failed |
| 8 | `EXIT_MODEL` | model API failure (unused since the agents run in the engineer's harness) |

| Command | Success fields |
| --- | --- |
| `ownit --version --json` | `{"version": "0.0.1", "contract": 5}` (no `ok`) |
| `ownit plan check [path] --json` | `{"ok": true, "plan_rev": "sha256:…", "steps": [{"number": 0, "title": "…", "intent": "…", "touches": [], "acceptance": "", "depends_on": [], "risk": null}]}` |
| `ownit init [--commit] --json` | `{"ok": true, "written": ["…"], "committed": "<sha>" \| null}`. `--commit` commits the config, settings and skills. `.ownit/config.json` if missing, the PreToolUse hook and the coder's allow list (`install.ALLOW`) merged into `.claude/settings.json`, the skills in `.claude/skills/` |
| `ownit config [--set KEY=VALUE]… --json` | engineer (the settings page). `--set` writes `.ownit/config.json` first (keys above). `{"ok": true, "initialized": true, "settings": {"integration_branch": "…" \| null, "max_unverified": 2, "require_quiz": true, "test_command": "…" \| null, "test_timeout": 300}, "target": {"name": "main" \| null, "source": "origin/HEAD"}, "branches": ["…"]}`. `initialized`: the config exists and `.claude/settings.json` has the hook; `branches`: local branches other than OwnIt's |
| `ownit discard <f> --json` | engineer. Removes B, A, A's worktree and the shared dir: `{"feature", "removed": ["…"]}` |
| `ownit allow <rule> --json` | engineer. Adds a permission rule (e.g. `Bash(pytest:*)`) to `.claude/settings.local.json` in A's worktree, ignored through `info/exclude`: `{"rule", "settings"}` |
| `ownit start <f> --json` | `{"ok": true, "feature": "tags", "target": "main", "refs": {"b": "<sha>", "a": "<sha>"}, "shared": "…", "worktree": "…"}`. Refused while `.claude/` has uncommitted changes |
| `ownit features --json` | `{"ok": true, "features": [{"name", "stage": "planning\|coding\|done", "title": "…" \| null}]}`, newest first. What the Start flow offers to continue |
| `ownit profile [--set <id>] --json` | `{"ok": true, "configured": false, "id": "software-general", "source": "embedded-default", "choices": [{"id", "summary"}]}`. `configured` turns true once `--set` (engineer only) writes `.ownit/profile.md` |
| `ownit spec --json` | grill-me; the confirmed spec summary on stdin, into `spec.md`: `{"path"}`. Refused once seeded |
| `ownit plan save --json` | grill-me; the draft plan on stdin, validated, into `plan.md`: `{"path", "plan_rev", "steps": 3}`. Refused once seeded |
| `ownit plan show --json` | `{"ok": true, "feature", "plan": {"title", "plan_rev", "steps": [<step>]} \| null, "spec": true, "error": "…" \| null}`: the draft the panel asks the engineer to approve |
| `ownit seed [--plan <file>] [--spec <file>] --json` *(Davide)* | engineer: Gate 2. `{"ok": true, "scoping": "…", "plan_rev": "sha256:…", "spec": true}`; calls `scoping.seed(shared, plan_text, spec_text)` with `spec.md` unless `--spec` is given |
| `ownit status --json` | `{"ok": true, "feature": "tags", "target": "main", "refs": {"b", "a"}, "pending": [<row>], "history": [<row> + "on_b"], "open": [<entry>], "rejected": [<entry>], "done": false, "interview": {"assessment", "b", "t", "summary", "current", "attested"} \| null, "coder": {"message", "t", "tool", "command"} \| null, "progress": {"total", "on_b", "working_on": {"kind": "fix", "entry"} \| {"kind": "waiting"} \| {"kind": "step", "number", "title"} \| null}, "window": {"unreviewed": 1, "ahead": 2, "max": 2}}`. A row is `{"commit", "step", "resolves", "subject", "explained", "verdict", "quiz", "tests_run"}`; `window.unreviewed` counts B..A commits with no verdict (what holds the coder back), `window.ahead` all of B..A; `progress.working_on` may be `{"kind": "paused", "entry"}` (a redo awaits review) and `progress.skipped` lists steps with no commit while later ones landed; `rejected` entries add `subject` and `dropped` [{commit, step, subject}]; `resolved` lists resolved entries; entries carry `reason` (a reject's type); `pending` is `B..A`, `history` is `base..A`; `rejected` lists every reject entry, open or resolved; `done` means every plan step is committed, B = A and no patch or reject is open |
| `ownit show <sha> --json` | `{"ok": true, "commit", "parent", "subject", "step", "resolves", "title", "explanation", "notes": [{"file", "line", "text"}], "verdict", "files": [{"path", "status": "added\|modified\|deleted", "added", "removed"}], "symbols": [{"name", "kind", "file", "line", "end", "change": "new\|edited"}], "used_by": [{"symbol", "file", "line", "text"}], "tests": {"changed", "covering"}, "plan": {"depends_on", "needed_by", "touches", "outside_touches"}, "replaces": {"commit", "reason", "note"} \| null, "tests_run": <tests record> \| null, "quiz": <quiz record> \| null, "quiz_rounds": [<round>], "quiz_questions": 5, "acceptance": {"verdict": "met\|not met\|unclear", "text"} \| null}`. Symbols come from Python's `ast`; `used_by` is `git grep -w` in the commit's tree |
| `ownit next [--wait <s>] --json` | coder. `{"action": "fix", "entry": <entry>, "steers": [<entry>]}`, `{"action": "go", "step": {"number", "title", "intent", "touches", "acceptance", "depends_on", "risk"}, "last": <bool: every other step is committed>, "steers": […]}`, `{"action": "waiting", "reason": "…"}` (after waiting up to `--wait`, default 60 s), `{"action": "done"}` |
| `ownit commit <step> -m <msg> [--resolves S<n>] --json` | coder. Commits A's worktree with the trailers: `{"step": 4, "commit": "<sha>", "resolves": null}`. A new step is refused (`EXIT_STALE`) while the window is full; a fix never is |
| `ownit explanation <sha> --json` | explain agent; text on stdin. `{"commit": "<sha>"}` |
| `ownit test <sha> --json` | explain agent. Runs `test_command` (config), else one guessed from the commit (`npm`/`pnpm`/`yarn test`, `go test ./...`, `cargo test`, pytest with the project's `.venv` Python), in a scratch worktree at the commit with the checkout's `node_modules` linked in, timeout `test_timeout`: `{"commit", "ran", "passed", "exit_code", "command", "tail", "seconds", "t"}`. `ran` is false when nothing could run (no command, a missing tool or package); `passed` is then false too. `ran` is false only when the runner is missing (exit 127, `No module named pytest`) or it found no test; any other non-zero exit is a failure. When the coder's whole-suite `--here` run (no `scope`) passed on the commit's exact tree with the same command, that record is reused (`reused: true`); a narrowed run is not |
| `ownit test <sha> --touched --json` | panel, while the engineer reviews the commit. Runs only the test files for the files the commit touched (tests it changed, `test_<module>.py` / `<module>_test.py` / `<name>.test.<ext>` for each changed file, tests calling a changed function), with the same command; other runners run whole, only when such a file exists. The record above plus `touched: true` and `scope` (pytest). No such test: nothing runs, `ran: false`, `skipped: true`. A passing `--here` run on the same tree whose scope covered them is reused |
| `ownit test --here [files] --json` | coder, before `ownit commit`. Runs the same command in A's worktree, with `files` appended for pytest: `{"tree", "ran", "passed", "exit_code", "command", "base_command", "scope"?, "tail", "seconds", "t"}` |
| `ownit quiz <sha> --answer <a> --scope function\|file\|commit --statement <text> --correct true\|false [--round <n>] [--kind first\|retest-missed\|retest-commit] [--where <path:line[-end]>] [--explanation <text>] [--confidence guess\|fairly sure\|sure] [--why <text>] --json` | explain agent, after each answer in the approval quiz. Adds the question to round `n` (1-based; `n` is the current round or the next, which starts it as `kind`; round 1 on a quiz that has a result starts a new attempt and keeps the old one under `earlier`). `{"commit", "round", "kind", "score": "3/5", "passing": false, "question"}`; `passing` is 80% or more right. A `<round>` is `{"kind", "t", "score", "questions": [{"scope", "explanation", "where", "statement", "answer", "correct", "confidence", "why", "t"}]}`. Every quiz write also rewrites `quiz-log.md` in the shared dir |
| `ownit quiz-log [--out <path>] --json` | engineer. `{"path", "out", "text"}`: the feature's quiz log as markdown (every attempt, round and answer), also copied to `--out` |
| `ownit quiz-misses --json` | explain agent (signoff interview), panel (signoff card). How the engineer did the first time on each approved commit (`base..B`): the first round of its first attempt. `{"quizzed": 3, "asked": 15, "missed": 2, "size": "none\|refresher\|full\|unknown", "misses": [{"commit", "scope", "where", "statement", "answer", "confidence", "why"}]}`. `size` sizes the signoff interview: `none` no questions, `refresher` (at most 3 misses and at most 20% of the questions) one question per miss, `full` a full quiz on the missed areas, `unknown` no logged answers (size by the commits instead) |
| `ownit quiz <sha> --result pass\|fail --summary <text> [--asked <n>] [--missed <n>] --json` | explain agent, after the approval quiz. Writes `quiz/<sha>.json` in the shared dir: `{"commit", "result", "t", "asked", "missed", "summary", "rounds"?}`; without `--asked`, asked and missed are counted from the recorded rounds. Only for a commit in `B..A`; `missed` ≤ `asked`. A `pass` is refused (`EXIT_USAGE`) when the attempt's last recorded round is below 80% |
| `ownit engineer [--kind solid\|shaky\|misconception --text "<line>"] --json` | explain agent. Without `--kind`: `{"entries": [{"kind", "feature", "date", "text"}]}`; with it, appends one note and returns it |
| `ownit interview --assessment pass\|fail --summary <text> [--tradeoff <t>]… [--risk <r>]… --json` | explain agent. Writes `interview.md`: `{"assessment", "b", "t", "summary"}`. The interview is `current` while B stays at `b`, or B is only its stamp commit on top of `b`; then `attested` is the stamp commit's sha (else `null`) |
| `ownit verdict <sha> approve\|patch\|reject [--note <text>] [--reason <type>] [--force] --json` | engineer. Reject needs `--reason` (misread-plan, approach, bug, scope, quality, other). Approve needs a passed quiz for the commit when `require_quiz` (default true); `--force` overrides. `{"commit": "<sha>", "action": "patch", "entry": "S3" \| null, "b": "<sha>"}`; a reject adds `"wip": "<sha>" \| null`, the coder's uncommitted work kept as a commit under `refs/ownit/rejected/<f>/` before A's worktree is reset and cleaned. Only the next commit in `B..A` (`EXIT_STALE` otherwise); patch and reject need `--note` |
| `ownit steer <text> --json` | engineer. `{"entry": "S4"}` |
| `ownit attest --interview passed\|failed [--summary <text>] [--conversation <session>] [--no-transcript-ok] [--no-push] --json` | engineer. Writes a GSA v1.0 attestation (FLOW.md card 10): `[SIGNOFF <short>]` subject, `Signoff-*` then `OwnIt-*` trailers, mirrored to `refs/notes/signoff` on the reviewed commit and tree. The transcript comes from `--conversation` (the explainer's session) or the environment; without one, `--no-transcript-ok` is required. Without `--summary`, uses `interview.md` (`EXIT_USAGE` if none, `EXIT_STALE` if not current). `{"commit": "<sha>", "note": true, "pushed": true, "pr": "<url>" \| null, "compare": "<url>" \| null, "body": "…", "messages": […]}`. Refused unless `B..A` is empty and no patch/reject is open, and once B is already stamped (`EXIT_STALE`); `failed` is refused. Pushes B and `refs/notes/ownit` when `origin` exists, then runs `gh pr create` when `gh` is installed |
| `ownit hook` | Claude Code hooks. Notification in the coder's worktree writes `coder.json`; PostToolUse, UserPromptSubmit and Stop remove it. As the `PreToolUse` hook it reads the hook JSON on stdin; prints a deny decision or nothing. Denies `ownit verdict` / `attest` / `discard` / `allow` / `seed` / `profile --set` / `config --set` from agents, and the coder's first call after `scoping.md` changed (`ownit next` passes). The same commands refuse (`EXIT_STALE`) when run from inside the coder's worktree |

`plan check` defaults to `plan.md` in the repository root and writes nothing.
