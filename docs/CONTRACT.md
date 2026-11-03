# Contract v2

The interface between the core, the agents (MCP), the VS Code extension (CLI + shared dir) and the skills.
Any breaking change bumps `CONTRACT_VERSION` in `src/explain/__init__.py`. Adding an optional field is not breaking;
renaming, removing or changing the meaning of one is. The extension refuses to run when
`explain --version --json` reports a contract it does not know (NFR-8).

v2 replaces the ledger with refs and a shared dir, and batches with single commits. The design behind it is
`docs/FLOW.md`. Sections marked *(MVP1)* are scaffolded but not implemented yet.

## 1. plan.md

`plan.md` lives in the feature's shared dir (section 2). Grill-me writes it; `explain plan check <path>` validates
it; `explain seed` copies the approved plan into `scoping.md`.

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

| Key | Required | Value | Parsed as (`explain.plan.Step`) |
| --- | --- | --- | --- |
| `intent` | yes | one line: why the step exists | `intent: str` |
| `touches` | no | comma-separated repo-relative paths | `touches: list[str]` |
| `acceptance` | no | one line: how a reviewer knows it works | `acceptance: str` |
| `depends-on` | no | comma-separated `#n` | `depends_on: list[int]` |
| `risk` | no | one of the risk values below | `risk: str \| None` |

**Risk values** are a declared hint for the commit grade (FR-6). The grade itself comes from `signals.grade()`.
A declared risk can only raise the grade, never lower it.

| `risk` | Matches `signals.py` Tier-2 trigger |
| --- | --- |
| `auth` | `security-auth` |
| `schema` | `schemas-migrations` |
| `public-api` | `public-api-contracts` |
| `science` | `scientific-computation` |
| `blast-radius` | `executable-blast-radius` |

**Validation errors** (`ExplainError(EXIT_USAGE)`, exit 2). The message names the step and the problem:

- no steps; a heading that doesn't match `## #<n> <title>`; numbering that doesn't run `#0, #1, …`
- a missing `intent`; an unknown key; a repeated key; an unknown `risk` value
- `depends-on` naming a step that doesn't exist or the step itself; a dependency cycle

**Revision.** `plan.revision(text)` returns `"sha256:" + sha256(text)`. The text is first encoded as UTF-8, and
CRLF and CR line endings are converted to LF. So the same plan has the same revision on every OS.
Any other edit, even whitespace, is a new revision. The attestation commit records it in `Explain-Plan`.

## 2. State *(MVP1)*

Per feature `<f>` (lower case, `[a-z0-9][a-z0-9._-]*`), all names from `explain.state`:

| Name | Ref | Meaning |
| --- | --- | --- |
| B | `refs/heads/explain/<f>` | approved commits only; becomes the PR |
| A | `refs/heads/explain-work/<f>` | commits the coder has written |

B is an ancestor of A. Commits awaiting review are those in `B..A`. Only an approval moves B forward; a reject
resets A to B. Every ref move is `git update-ref <ref> <new> <old>`; when the ref moved in between, the command
fails with `EXIT_STALE`.

**Shared dir.** `<git-common-dir>/explain/<f>/`, shared by every worktree. Only the core writes there, under
`<shared>/explain.lock` (`explain.lock.locked`).

```
plan.md              written by grill-me, approved at Gate 2
scoping.md           the coder's only input
commits/<sha>.md     explanation and verdict for one commit
seen                 hash of scoping.md the coder last saw
work/                worktree for A
```

**scoping.md.**

```markdown
# Scoping: <plan title>

## Plan
<the approved plan.md, verbatim>

## Open
### S3 patch #3 abc1234 (bmmaina@bu.edu)
<note>

### S4 steer (bmmaina@bu.edu)
<note>

## Resolved
### S1 reject #2 def5678, redone as 9ab0cde
```

Entry ids run `S1, S2, …` and are never reused. Kinds are `patch`, `reject` (both name the step and commit) and
`steer`. An entry moves to Resolved when a commit naming it in `Explain-Resolves` is approved.

**Trailers** on every coder commit:

```
Explain-Step: #3
Explain-Resolves: S3        (fix and redo commits only)
```

## 3. MCP tools (`explain mcp`, stdio) *(MVP1)*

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
{"ok": false, "code": 3, "reason": "HEAD commit has no `Explain-Step: #5` trailer"}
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

There is no verdict tool. The `PreToolUse` hook (`explain hook`) denies an agent's shell command running
`explain verdict`.

## 4. CLI `--json`

Every command accepts `--json`. With `--json`, stdout carries exactly one JSON object, and messages go to stderr.
Commands that act on a feature take `--feature <f>`, defaulting to the current branch when it is A or B.

**Success** has `"ok": true` plus the command's fields.

**Failure** prints this object on stdout:

```json
{"ok": false, "code": 3, "error": "refs/heads/explain/tags moved since it was read; re-read and retry"}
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
| `explain --version --json` | `{"version": "0.0.1", "contract": 2}` (no `ok`) |
| `explain plan check [path] --json` | `{"ok": true, "plan_rev": "sha256:…", "steps": [{"number": 0, "title": "…", "intent": "…", "touches": [], "acceptance": "", "depends_on": [], "risk": null}]}` |
| `explain init --json` *(MVP1)* | `{"ok": true, "written": ["…"]}` |
| `explain start <f> --json` *(MVP1)* | `{"ok": true, "feature": "tags", "target": "main", "refs": {"b": "<sha>", "a": "<sha>"}, "shared": "…", "worktree": "…"}` |
| `explain seed <f> --json` *(MVP1)* | `{"ok": true, "scoping": "…", "plan_rev": "sha256:…"}` |
| `explain status --json` *(MVP1)* | `{"ok": true, "feature": "tags", "refs": {…}, "unreviewed": 1, "max": 2, "open": [<entries>]}` |
| `explain next --json` *(MVP1)* | same object as `plan_next()` |
| `explain commit <step> --json` *(MVP1)* | same object as `commit_step()` |
| `explain verdict <sha> --action approve\|patch\|reject [--note <text>] --json` *(MVP1)* | `{"ok": true, "commit": "<sha>", "action": "patch", "entry": "S3" \| null, "b": "<sha>"}` |
| `explain steer <text> --json` *(MVP1)* | `{"ok": true, "entry": "S4"}` |
| `explain attest [--practice] --json` *(MVP1, shape open)* | `{"ok": true, "commit": "<sha>", "note": true, "pushed": true}` |
| `explain hook` *(MVP1)* | Claude Code `PreToolUse` hook: reads the hook JSON on stdin, prints the hook decision |

`plan check` defaults to `plan.md` in the repository root and writes nothing. `patch` and `reject` need `--note`.
