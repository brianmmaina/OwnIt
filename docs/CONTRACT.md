# Contract v1

The interface between the core, the coding agent (MCP), the VS Code extension (CLI + ledger file) and the skills.
Any breaking change bumps `CONTRACT_VERSION` in `src/explain/__init__.py`. Adding an optional field is not breaking;
renaming, removing or changing the meaning of one is. The extension refuses to run when
`explain --version --json` reports a contract it does not know (NFR-8).

## 1. plan.md

`plan.md` lives at the repository root. Grill-me writes it; `explain plan check` validates it.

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

**Risk values** are a declared hint for the batch grade (FR-6). The grade itself comes from `signals.grade()`.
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
Any other edit, even whitespace, is a new revision. Every `batch_closed` event records the revision that
batch was built from.

## 2. Ledger

**File.** `<git-common-dir>/explain/ledger.jsonl` (see `gitops.git_common_dir`), so every linked worktree shares it.
It holds one JSON object per line, UTF-8, ending in `\n`. The ledger is append-only and nothing rewrites it (NFR-2).

**Lock.** A writer holds `<git-common-dir>/explain/ledger.lock` while it appends. It creates the file with
`O_CREAT | O_EXCL` and removes it afterwards. If the lock already exists, the writer retries for up to 5 seconds
and then fails with exit 3. The lock holds the writer's `pid` and `host`. A lock older than 30 seconds, or (on
macOS and Linux) one whose writer on this host is no longer running, is treated as left over from a crashed writer
and removed. Each append is written with one `write()` call, then `flush()` and `fsync()`.

**Reading.** `ledger.read()` returns the events in file order. A last line without a `\n`, or that doesn't
parse as JSON, comes from a writer killed mid-append. `read()` skips it, and the next `append()` first
truncates it. A malformed line anywhere else is corruption: exit 6, naming the line number.

**Common fields.** Every event has `v` (event schema version, `1`), `t` (UTC time, `YYYY-MM-DDTHH:MM:SSZ`,
from `errors.utc_now()`) and `type` (one of `ledger.EVENT_TYPES`).

**Identifiers.**

- **Session:** the name in `explain/work/<session>` and `explain/verified/<session>`, from `explain init` or the branch.
- **Step:** its `#n` number as an integer.
- **Batch:** `B1`, `B2`, …, in the order batches close within a session.
- **Commit:** a full 40-hex SHA.

```json
{"v":1,"t":"2026-10-21T15:04:05Z","type":"plan_revised","session":"tags","plan_rev":"sha256:…","steps":[0,1,2,3,4,5]}
{"v":1,"t":"…","type":"step_started","session":"tags","step":3}
{"v":1,"t":"…","type":"step_committed","session":"tags","step":3,"commit":"<sha>"}
{"v":1,"t":"…","type":"batch_closed","session":"tags","batch":"B2","steps":[2,3],"base":"<sha>","head":"<sha>","plan_rev":"sha256:…","fingerprint":"sha256:…","grade":"normal","triggers":[]}
{"v":1,"t":"…","type":"checks_ran","session":"tags","batch":"B2","results":[{"name":"ruff","status":"pass","summary":"0 findings"},{"name":"pytest-impacted","status":"fail","summary":"1 failed of 4","detail":"tests/test_cli.py::test_list_tag"}]}
{"v":1,"t":"…","type":"explained","session":"tags","batch":"B2","fingerprint":"sha256:…","model":"claude-haiku-5-5","overview":"…","notes":[{"id":"n1","file":"notes/cli.py","line":42,"kind":"deviation","text":"…"}]}
{"v":1,"t":"…","type":"verdict","session":"tags","batch":"B2","fingerprint":"sha256:…","action":"verify","by":"<email>","note":""}
{"v":1,"t":"…","type":"steer","session":"tags","text":"use the query helper from #2","by":"<email>"}
{"v":1,"t":"…","type":"reset","session":"tags","batch":"B2","to":"<sha>","rejected_ref":"refs/explain/rejected/tags/B2","steps":[2,3]}
```

**Field notes.**

- `batch_closed.fingerprint` equals `snapshot.fingerprint(base, head, capture_diff(base, head), plan_rev)`.
- `grade` is one of `signals.GRADES` (`low`, `normal`, `high`). `triggers` lists the Tier-2 trigger names that made it high.
- `checks_ran.results[].status` is `pass`, `fail` or `skipped`. `detail` is optional.
- `explained.notes[].kind` is `deviation` (out-of-plan or not matching the step), `risk`, `question` or `info`.
- `verdict.action` is one of `verify.ACTIONS`. For `patch`, the follow-up `fixup!` commit belongs to the same batch;
  closing it again records a new `batch_closed` with the same `batch` id and a new fingerprint.
- `reset.steps` are the unverified steps that return to `planned` (FR-10).

**Fold.** `ledger.fold(events)` returns the current state, which is also what `explain status --json` prints in `state`:

```json
{
  "session": "tags",
  "plan_rev": "sha256:…",
  "steps": {"0": "verified", "1": "verified", "2": "committed", "3": "committed", "4": "planned", "5": "planned"},
  "batches": [
    {"batch": "B1", "steps": [0, 1], "fingerprint": "sha256:…", "grade": "normal", "state": "verified"},
    {"batch": "B2", "steps": [2, 3], "fingerprint": "sha256:…", "grade": "normal", "state": "unverified"}
  ],
  "unverified": ["B2"],
  "inbox": [{"t": "…", "kind": "steer", "text": "use the query helper from #2"}]
}
```

- **Step states:** `planned` → `started` → `committed` → `verified`. A `reset` sends steps back to `planned`.
- **Batch states:** `unverified`, `verified` or `rejected`. A batch with a `patch` verdict stays `unverified` until it's verified.
- **Inbox:** steer texts and reject notes not yet delivered to the coder. The `inbox()` MCP call returns them and records that.

## 3. MCP tools (`explain mcp`, stdio)

The server speaks MCP over stdio. Every tool returns one JSON object as text content. Refusals are normal
results with `ok: false`, not MCP errors, so the agent can read the reason.

**`plan_next()`**, called by the coder before each step:

```json
{"ok": true, "action": "go", "step": {"number": 4, "title": "…", "intent": "…", "touches": ["…"], "acceptance": "…", "depends_on": [0], "risk": "schema"}}
{"ok": true, "action": "wait", "waiting_on": "B1", "reason": "2 unverified batches (max 2)"}
{"ok": true, "action": "done"}
```

`plan_next()` records `step_started` when it answers `go`.

**`commit_step(step)`**, called by the coder after committing on `explain/work/<session>`:

```json
{"ok": true, "step": 4, "commit": "<sha>", "batch_closed": null}
{"ok": true, "step": 5, "commit": "<sha>", "batch_closed": {"batch": "B3", "grade": "high"}}
{"ok": false, "code": 3, "reason": "HEAD commit has no `Explain-Step: #5` trailer"}
```

`commit_step` refuses when any of these hold:

- the HEAD commit lacks an `Explain-Step: #<step>` trailer (FR-3)
- the step wasn't started
- the window is full

**`inbox()`**, called by the coder:

```json
{"ok": true, "messages": [{"t": "…", "kind": "steer", "text": "…"}, {"t": "…", "kind": "reject", "batch": "B2", "text": "…"}]}
```

**`batch_get(batch)`**, called by the explainer:

```json
{"ok": true, "batch": "B2", "steps": [2, 3], "base": "<sha>", "head": "<sha>", "fingerprint": "sha256:…", "grade": "normal", "triggers": [], "plan_excerpt": "## #2 …\n…", "diff": "diff --git …", "checks": [ … ]}
```

There is no verdict tool. Only the CLI records verdicts, and the Claude Code `PreToolUse` hook blocks the agent
from running `explain verdict`.

## 4. CLI `--json`

Every command accepts `--json`. With `--json`, stdout carries exactly one JSON object, and messages go to stderr.

**Success** has `"ok": true` plus the command's fields.

**Failure** prints this object on stdout:

```json
{"ok": false, "code": 3, "error": "stale fingerprint: batch B2 is now sha256:…"}
```

The process exits with that `code`.

| Exit | Name (`errors.py`) | Meaning |
| --- | --- | --- |
| 0 | `EXIT_OK` | success |
| 2 | `EXIT_USAGE` | bad arguments, invalid `plan.md`, malformed config |
| 3 | `EXIT_STALE` | refused: window full, stale fingerprint, moved branch, ledger lock timeout |
| 5 | `EXIT_PROFILE` | domain profile missing or unreadable |
| 6 | `EXIT_GIT` | git command failed, or ledger corrupt |
| 8 | `EXIT_MODEL` | model API failure |

| Command | Success fields |
| --- | --- |
| `explain --version --json` | `{"version": "0.0.1", "contract": 1}` (no `ok`, unchanged since week 0) |
| `explain plan check [path] --json` | `{"ok": true, "plan_rev": "sha256:…", "steps": [{"number": 0, "title": "…", "intent": "…", "touches": [], "acceptance": "", "depends_on": [], "risk": null}]}` |
| `explain plan rev [path] --json` | `{"ok": true, "plan_rev": "sha256:…", "previous": "sha256:…" \| null, "recorded": true}` (appends `plan_revised` only when the revision changed) |
| `explain status --json` | `{"ok": true, "state": <fold>, "window": {"max": 2, "unverified": 1, "may_start_next": true, "waiting_on": null}}` |
| `explain next --json` | same object as `plan_next()` |
| `explain commit <step> --json` | same object as `commit_step()` |
| `explain verdict <batch> --fingerprint <fp> --action verify\|patch\|reject [--note <text>] --json` | `{"ok": true, "batch": "B2", "action": "verify", "fingerprint": "sha256:…"}` |
| `explain steer <text> --json` | `{"ok": true, "queued": true}` |
| `explain ask <batch> --hunk <id> <question> --json` | `{"ok": true, "batch": "B2", "hunk": "<id>", "answer": "…", "model": "…"}` |

`plan check` and `plan rev` default to `plan.md` in the repository root. `plan check` validates and writes nothing.
`plan rev` validates, then records a revision.
