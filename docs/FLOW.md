# Flow (redesign, draft)

A running description of the simplified design, one card per box in the swimlane drawing. It records what was
decided and what is still open. It is not the contract: once the design settles, the parts that cross the
core/extension boundary move into `docs/CONTRACT.md` with a version bump.

## The picture in one paragraph

The engineer agrees a spec and a plan with the explain agent. The coding agent implements the plan on branch A,
one commit per step, at most N commits ahead of what the engineer has approved. The explain agent explains each
new commit, and the engineer approves, patches or rejects it in the panel, in order. Approving a commit moves it
onto branch B, so B only ever holds approved code.
Feedback travels back to the coding agent through `scoping.md`. When everything is approved, the engineer is
interviewed on the change, the explain agent writes an attestation commit on B, and B becomes the PR to the target
branch. Branch A is never merged.

## Lanes

| Lane | Who | Works on |
| --- | --- | --- |
| Engineer | the human | VS Code: the Explain panel (diff, explanation, buttons) and the explain agent's session (chat) |
| Explain | explain agent, the engineer's own Claude Code session | reads commits in B..A (no checkout needed) |
| Shared | written only by the core; files in `<git-common-dir>/explain/<feature>/` | `plan.md`, `scoping.md`, per-commit explanations and verdicts |
| Coding | coding agent, the engineer's own Claude Code session | branch A (its worktree) |
| Target branch | the PR | receives B. User-selectable (`main`, `dev`, ...) |

The target branch is `integration_branch` in `.explain/config.json`, falling back to the remote's default branch
(`config.integration_branch()`, already built). Nothing in the flow assumes `main`.

## State: two branches instead of a ledger

A and B are two pointers on one line of commits. B is the approved part; B..A is what awaits review.

```
#0 ── #1 ── #2 ── #3 ── #4
       ▲                 ▲
       B                 A
   (approved)     (#2..#4 awaiting review)
```

- B (`explain/<feature>`): approved commits only. Always safe to push; becomes the PR.
- A (`explain-work/<feature>`): commits written so far. Not `explain/<feature>/work`: git keeps refs as paths,
  so a branch `explain/<feature>` blocks any `explain/<feature>/<x>`.
- Invariant: B is an ancestor of A. Nothing is ever committed on B that A lacks until Attest, which is why
  `scoping.md` lives in the shared git dir and not on B.
- Window: the commits in B..A. The coder waits when this reaches N.
- Moving either is a compare-and-swap `git update-ref` through `GitRepo`.
- Decided (Brian): earlier drafts had a third ref, `approved`, with B in between ("sent for review"). Nothing made
  B mean anything different from A or `approved`, so B became the approved branch and the third ref went away.

---

## 1. Spec

- **Does:** the engineer explains the codebase and the goal in their own words; grill-me summarizes back and the
  engineer confirms (grill-me's Gate 1).
- **Input:** the engineer.
- **Output:** a confirmed summary, kept in the conversation.
- **Who:** engineer talks, explain agent listens.
- **Code:** `skills/grill-me` §2. Keep.

## 2. Grill-me

- **Does:** analyzes the codebase privately, grills the engineer on each proposed step (mechanics and intent,
  trade-offs and edge cases, failure loudness, ownership), then writes `plan.md`.
- **Input:** the confirmed spec and the codebase.
- **Output:** `plan.md` (CONTRACT §1), which must pass `explain plan check`. One step = one commit.
- **Who:** explain agent.
- **Code:** `skills/grill-me`, `plan.py`, `profiles.py`. Keep.

## 3. Gate approval

- **Does:** the engineer approves every step of `plan.md`, or asks for changes until they can (grill-me's Gate 2).
- **Input:** draft `plan.md`.
- **Output:** approved `plan.md`, and the first version of `scoping.md` ("seed").
- **Who:** engineer.
- **Code:** grill-me §4. Seeding `scoping.md` is new. The JSON-to-ledger half of `plan rev` goes away.
- **Decided:** grill-me writes `plan.md` into the shared dir, not the repo root. Approving the gate runs
  `explain seed`, which copies the plan verbatim into `scoping.md` (the plan is fixed after the gate).

## 4. Code (at most N ahead)

- **Does:** implements the plan one step per commit on A, each with an `Explain-Step: #n` trailer.
- **Input:** `scoping.md` only (plan, patches, rejections, steers).
- **Output:** commits on A.
- **Who:** coding agent, via the `explain-code` skill.
- **Loop:** `explain next` answers fix / go / waiting / done; code it; `explain commit` makes the commit itself
  (with the trailers) and refuses a new step when the window is full. The coder never runs `git commit`.
- **Decided:**
  - Any `scoping.md` update reaches the coder (see "Waking the agents"). This replaces `inbox()`.
  - Before the next plan step, the coder handles every open patch and reject. `explain next` returns them first.
  - On a full window, `explain next` waits (up to a minute, then says "waiting"), so the coder is never idle (see
    "Waking the agents").
  - A fix commit is allowed even when the window is full; otherwise the coder and B wait on each other.
- **Code:** `coder.py` (`next_action`, `commit`), `window.py`, `config.py` (N = `max_unverified`),
  `skills/explain-code`. MCP tools come after MVP1.
- **Open:** keep `high_grade_window` (window of 1 after a high-risk commit)? When the window is full, always stop,
  or allow an independent step?

## 5. Commit to branch B

- **Does:** puts an approved commit on B.
- **When:** on approval, not when the coder commits. The explain agent reads new commits straight from B..A.
- **How:** fast-forward B to the approved commit. A only ever adds on top of B, so no cherry-pick, no merge.
- **Code:** `state.move_ref` (compare and swap). `snapshot.py` is gone: the commit sha already pins the exact
  reviewed state.

## 6. Explain each commit

- **Does:** checks the commit against its plan step and explains it, overview first, then detail with cited lines.
  Flags deviations (e.g. a file outside the step's `touches`). Answers the engineer's questions in its session.
  Never grades or passes a commit; only the engineer decides.
- **Input:** the commit diff, its plan step (from the trailer), check results.
- **Output:** an explanation per commit sha in the shared dir. At Attest it goes into the git note on the
  attestation commit, so it travels with B.
- **Who:** explain agent, a real Claude Code session (decided). It finds unexplained commits with
  `explain status` and stores each explanation with `explain explanation <sha>` (text on stdin).
- **Per commit:** signals (grade, triggers) → checks (lint, affected tests) → explanation.
- **Decided:** checks finish before the explanation starts. High-grade commits use `escalation_model`.
- **Code:** `signals.py` (built, keep), `checks.py` (stub), `skills/explain-review` (TODO, the salvaged
  git-signoff explanation rules are a good base). `explainer.py` mostly goes: the agent replaces the single API call.

## 7. Review (ask + decide)

- **Does:** the engineer reads the commit and its explanation, asks questions, and decides.
- **Input:** diff (Files ±), explanation, check results.
- **Output:** a verdict with who (`git config user.email`) and a note, stored next to the commit's explanation.
- **Who:** engineer. Decisions in the Explain panel; questions in the explain agent's session, side by side in
  VS Code. (Earlier the chat was to live in the panel; that needs the panel to run the model, which needs an API
  key. See "Hosting the agents".)
- **Actions:**
  - **Approve:** fast-forwards B to the commit.
  - **Patch:** the note goes to `scoping.md`; the coder writes a fix commit, which is reviewed and approved like any
    other. B cannot pass a patched commit until its fix is approved; later commits can still be reviewed
    meanwhile, and B then jumps to the fix.
  - **Reject:** see 8.
  - **Steer:** free-form direction not tied to a commit; a `scoping.md` write.
- **Decided:** reviews are strictly in order. Only approvals count.
- **Kept from today:** the coder cannot approve its own work (no verdict MCP tool; the `PreToolUse` hook blocks
  `explain verdict`). A verdict names the exact commit it reviewed.
- **Code:** `verdict.py` (built; rebind from batch + fingerprint to commit sha), `vscode/` (stub with the command
  names).

## 8. Reject

- **Does:** removes commit #k and everything after it, and has the coder redo them.
- **Steps:** write the rejection and reason to `scoping.md`; reset A to #k's parent (commits before #k that are
  reviewed but not yet on B, say approved behind a patch, are kept); the coder sees it before its next tool call
  and redoes step #k with `--resolves`.
- **Why it is safe:** reviews are in order, so everything after #k is unreviewed. No approved work is lost and no
  revert is needed. The most a reject can throw away is N commits.

## 9. Attest (gitsignoff)

- **Does:** interviews the engineer on the finished change, then writes the attestation commit on B.
- **Interview modes** (feedback from Libby via Jerry):
  - **Recorded:** the real signoff. Passing it is what allows the attestation commit.
  - **Unrecorded (practice):** the same interview, nothing written, no attestation. git-signoff already draws this
    line (practice vs real interview).
- **Interview from:** either B (the feature) or the target branch (code already there).
- **Precondition for recorded:** B = A (nothing awaiting review), and `scoping.md` has no open entries.
- **Who:** the explain agent interviews in its session; the core writes the commit and note (`explain attest`).
- **Output, following git-signoff:**
  1. **Attestation commit on B.** Its tree equals its parent's, so the PR diff is exactly the feature code. The
     message carries the stamp as trailers:

     ```
     Attest: Tags for notes

     Explain-Attested-By: bmmaina@bu.edu
     Explain-Plan: sha256:…
     Explain-Commits: 7 approved (2 patched, 1 rejected and redone)
     Explain-Interview: passed
     ```

  2. **A git note on that commit** (`refs/notes/explain`) holding the full record: the plan, the final
     `scoping.md`, every commit's explanation and verdict, and the interview summary. This is how "it's there when
     we commit with signoff" without adding files to the PR.
  3. **Push** B and the notes. `push_notes` merges remote notes first (`cat_sort_uniq`).
- **Practice mode:** the same interview; no commit, no note.
- **Failure:** if the note fails after the commit is written, roll the commit back and say exactly what did and
  did not get undone (the salvaged rollback already refuses to claim a state that is not true).
- **Afterwards:** delete A and its worktree; the shared dir can go, since the note holds the record.
- **Code:** `gitops.py` already has the salvaged notes helpers, notes push and rollback (built). To write: the
  commit itself (git-signoff's `commit-tree` + `--force-with-lease` pattern is pointed at in `gitops.py`) and
  `explain attest`. `gitops.py`'s branch prefixes (`explain/work/`, `explain/verified/`, `refs/explain/rejected/`)
  change to the new names.
- **Open:**
  - Who decides the interview passed: the explain agent, or the engineer confirming the agent's assessment?
  - A failed recorded interview: retake right away, or go back to review first?
  - GitHub does not show git notes. Is the trailer stamp plus a PR description enough for reviewers there, or
    should the record also be visible in the PR?
  - Is an interview from the target branch always practice? If recorded, what does it attest, with no B commit?

## 10. PR with human review stamp

To map. What the stamp is, and who opens the PR. The PR targets the configured target branch.

---

## scoping.md

- **One writer: the core.** It writes `scoping.md` when the gate is approved (`explain seed`) and when the panel
  records a patch, reject or steer (`explain verdict`, `explain steer`). Agents only read it.
- **Entries have ids** (`S1`, `S2`, ...). A fix or redo commit names the entry it addresses with a trailer:

  ```
  Explain-Step: #3
  Explain-Resolves: S3
  ```

  When that commit is approved, the core moves the entry to Resolved. An open entry with no resolving commit is
  still waiting.
- **Coder's rule:** handle every open patch and reject before the next plan step. A steer applies from then on and
  needs no commit of its own.

```markdown
# Scoping: Tags for notes

## Plan
(copied verbatim from the approved plan.md)

## Open
### S3 patch #3 abc1234 (bmmaina@bu.edu)
Rename parse_tags to split_tags; it doesn't parse.

### S4 steer (bmmaina@bu.edu)
Reuse the existing parser in plan.py instead of a new one.

## Resolved
### S1 reject #2 def5678, redone as 9ab0cde
### S2 patch #1 1a2b3c4, fixed by 77aa001
```

## Shared dir

```
<git-common-dir>/explain/<feature>/
  plan.md              written by grill-me, approved at the gate
  scoping.md           see above
  commits/<sha>.md     explanation and verdict per commit; shipped at Attest
  seen                 hash of scoping.md the coder last saw
  work/                worktree for branch A
```

## Hosting the agents: latch onto the harness

Explain does not run a model. Both agents are ordinary sessions of the engineer's own agent tool (Claude Code
first; `harness.py` already has Codex and Gemini adapters), under the engineer's own login and subscription. No API
key. Explain adds only what the harness already supports: skills and a hook. In MVP1 the agents call the CLI from
Bash; an MCP server (`explain mcp`) can come later.

- **Explain agent:** a background Claude Code session (`claude -p`, stream-json in and out) that the extension
  starts in the main checkout with a fixed read-only tool list. The engineer sees it only as the Explainer chat in
  the panel; the extension also sends it "New commits to explain." and "Ready to sign off." itself.
- **Coding agent:** an interactive Claude Code session in the A worktree, with explain-code, in a terminal in the
  bottom panel. Started with `--permission-mode acceptEdits` (every edit is reviewed as a commit anyway);
  `explain init` allows its routine commands, so the terminal only asks the engineer about unusual ones.
- **Explain panel (extension):** the left sidebar holds Commits (the B/A graph) and Review (explanation, impact,
  approve / patch / reject); the Explainer chat is an editor column on the right. Clicking a file opens VS Code's diff in the middle,
  with the explanation's Notes pinned to the changed lines as comment threads. It calls the CLI; it runs the
  explain agent but never calls a model API itself.
- Agents cannot record verdicts or attest: the `PreToolUse` hook denies any shell command running
  `explain verdict` or `explain attest`.
- **Open question (raise with Jerry):** earlier we rejected running `claude -p` from the extension as a gray area
  for login use by third-party tools. MVP1 v2 does it for the explain agent only, on the engineer's own machine
  and own installed Claude Code, because the chat has to live in the panel. If that is not acceptable, the
  fallback is the docked terminal from v1 (the Review and Commits views do not change).
- **Rejected alternatives:** hosting agents with the Agent SDK (needs an API key per engineer, hurts adoption);
  typing into a terminal with `terminal.sendText` (blind, and Enter can answer a permission prompt); channels /
  cross-session messaging (research preview, undocumented format).

## Waking the agents

No supported way exists to message an already-running session, and hooks fire only while an agent is working. So
the coder is never left idle: when it has nothing to do, it sits in a command that waits.

| Event | Noticed by | Then |
| --- | --- | --- |
| Window full | `explain next` | Waits until the window opens or a fix is needed, then answers fix or go. Says "waiting" after a minute; the skill runs it again |
| Coder commits | `explain commit` checks the window, commits on A | `explain status` lists it as unexplained; the explain agent picks it up |
| `scoping.md` changes while the coder works | `PreToolUse` hook compares the hash with `seen` | Denies that tool call with the change as the reason, updates `seen`. The stale action never runs (`explain next` passes) |

Hook context alone would arrive one call late (the model reads it after the hooked call runs), hence deny.
The explain agent needs no waiting command: the extension polls `explain status` and, when a commit is
unexplained and the agent is idle, sends it "New commits to explain."; when `done` turns true, "Ready to sign off."

## Startup

- **Once per repo, `explain init`:** `.explain/config.json` (target branch, N) if missing, the Claude Code
  `PreToolUse` hook merged into `.claude/settings.json`, and the skills in `.claude/skills/`.
- **Once per feature, the panel's Start button:**
  1. `explain start <feature>`: resolve the target branch; create B and A at its tip; add the A
     worktree; create the shared dir.
  2. Planning: grill-me in the main checkout (Davide's half), or an existing plan.md.
  3. On gate approval, `explain seed <feature>` writes `scoping.md`; the extension opens the coder's terminal on
     the right (`claude --permission-mode acceptEdits "/explain-code <f>"` in the A worktree) and starts the
     explain agent in the background (`/explain-review <f>`).

  Opening a terminal is only a convenience: the engineer can run the same commands by hand, in any harness.

## Across the flow

- **Failure cases:** coder crashes mid-window, engineer away for a day, a fix that gets patched again.

## CONTRACT v2 outline

Breaking, so `CONTRACT_VERSION` goes to 2. Commands that act on a feature take `--feature <name>`, defaulting to the
current branch when it is an explain branch.

- **§1 plan.md:** unchanged.
- **§2 Ledger → State:** the two branches and their names; the shared dir layout; the `scoping.md` format; the
  `Explain-Step` and `Explain-Resolves` trailers; the `commits/<sha>.md` format. Ref moves use
  `git update-ref <ref> <new> <old>`, so a concurrent move fails as `EXIT_STALE`.
- **§3 MCP tools:** later. The intended shape is kept in the contract; MVP1 agents use the CLI.
- **§4 CLI (MVP1, built):** `init`, `start`, `status`, `next`, `commit`, `explanation`, `verdict`, `steer`,
  `attest`, `hook`; `seed` is Davide's. Removed: `plan rev`, `ask`.
  - Exit codes: `EXIT_STALE` loses "ledger lock timeout"; `EXIT_GIT` loses "ledger corrupt".

## Feedback log

- **Target branch is user-selectable** (Jerry). Covered by `integration_branch`; lane renamed from "main".
- **Unrecorded interview option, run from the target branch or B** (Libby via Jerry). Folded into card 9.
- **No API key; latch onto the harness** (Brian). Agent SDK hosting dropped for adoption; agents run in the
  engineer's own Claude Code, woken by waiting MCP tools. Chat moves from the panel to the agent's session.
- **Chat should still feel like the panel** (Brian). MVP1 docks the agent's terminal beside the Explain view; a
  relayed chat box in the panel comes next, after a spike.
- **Make it native, not a bunch of terminals** (Brian, after the first dev run). Explain sidebar on the left
  (graph, review, explainer chat), diff in the middle with notes on the changed lines, coder terminal on the right
  so the engineer answers its permission prompts. Per-commit Impact (`explain show`). Interview starts by itself
  when everything is approved; the explainer records its summary (`explain interview`) and Attest uses it.
- **Visibility; review one by one; the chat walks you through** (Brian, second dev run). Chat moved to the bottom
  panel; selecting a commit opens its diff in the middle; Review says "Commit N of M". Explaining is background
  work, hidden unless "Show activity" is on; as each commit comes up, the explainer gives a short walkthrough
  (what, where to look as `path:line` links, what could break, one check question) and waits.
- **Easy to use** (Brian). Discard a feature in one click; `explain init --commit` commits the setup and
  `explain start` refuses while `.claude/` is uncommitted (a feature would get a coder without the hooks); a count
  on the Explain icon; plan progress and what the coder is doing; keyboard review (A/P/R, J/K, Enter); one Start
  form; the coder banner names the command it asks about and offers "Always allow", written per feature to an
  ignored `settings.local.json` (`explain allow`, engineer only). Trusting the repo once covers the coder's worktree.
- **The explanation comes from the chat** (Brian). When a commit comes up (or is clicked), the panel posts the
  explainer's stored explanation into the chat as its message, then the explainer follows up with where to look
  and a check question. Review keeps only the title, buttons, files and impact.
- **Layout, third pass** (Brian). Coder terminal in the bottom panel; Explainer chat as the right editor column;
  diff in the middle; the Explain sidebar is widened once so Review has room.

- **Start flow, reading gate, approval quiz** (Davide). The sidebar asks *New feature* or *Continue a feature*
  (`explain features`; "no features yet" when there are none). On first use in a repo it asks for the interview
  profile and explains both (`explain profile --set`, written to `.explain/profile.md`). grill-me then runs in the
  Explainer chat, not a terminal: open answer on the codebase first, then its private analysis, then the feature,
  Gate 1 (`explain spec`), a skeptical interview, and the draft plan (`explain plan save`), which the sidebar shows
  with **Approve plan**. That button is Gate 2 (`explain seed`, now engineer-only through the hook); `scoping.md`
  gets the spec summary and the plan. In review, every changed file opens in its own tab and Approve unlocks only
  after each is scrolled to its end (Patch and Reject work at once). Approve then starts a quiz in the chat:
  multiple choice aimed at the engineer's blind spots (the spec, their feedback, the codebase), an open question
  after every miss until it is understood; the explainer records the result (`explain quiz`) and the panel records
  the approval only on a pass. Colors and rules live in `vscode/media/theme.css` and `docs/THEME.md`.

## Code impact

What MVP1 does to each part of the repo. Deferred items stay as they are until after MVP1.

| Module | Verdict | What happens |
| --- | --- | --- |
| `errors.py` | keep | Exit-code meanings lose the ledger cases |
| `harness.py` | keep | Unchanged; used by field-study logs |
| `profiles.py` | keep | Unchanged; grill-me reads it |
| `plan.py` | keep | `parse` unchanged; `revision` feeds the `Explain-Plan` trailer |
| `signals.py` | keep | Unused in MVP1; grading and `high_grade_window` come later |
| `checks.py` | keep (stub) | Deferred; explanations say "no checks ran" |
| `config.py` | change | Drop `batch_size`; `max_unverified_batches` becomes `max_unverified`; model keys unused (the harness picks the model) |
| `gitops.py` | change | Keep `GitRepo`, notes helpers, rollback, `push_notes`; old prefixes and `promote`/`reset_to_verified` give way to `state.py` |
| `window.py` | change | Count commits in B..A instead of unverified batches |
| `verdict.py` | change | Bind to a commit sha; approve / patch / reject; writes the verdict and the `scoping.md` entry; moves or resets refs |
| `mcp_server.py` | later | Stub; MVP1 agents use the CLI |
| `commits.py` | new | `commits/<sha>.md` (explanation, verdict line), trailers, `status` |
| `coder.py` | new | `explain next` / `explain commit` |
| `hook.py` | new | The PreToolUse hook |
| `cli.py` | change | Add `start`, `seed`, `attest`, `hook`; `verdict` on a sha; drop `plan rev`, `ask`; contract 2 |
| `install.py` | change | `run_init` writes config, the `PreToolUse` hook (`explain hook`), skills |
| `state.py` | new | Feature names, ref names, shared dir paths, compare-and-swap ref moves, `start` |
| `scoping.py` | new | Seed, add entry, resolve entry, read open entries; trailer parsing |
| `attest.py` | new | Attestation commit (empty tree, trailers) and note |
| `lock.py` | new | The ledger's cross-platform O_EXCL lock, moved out, guarding the shared dir |
| `ledger.py` | delete | Replaced by the refs and the shared dir (its lock lives on in `lock.py`) |
| `snapshot.py` | delete | The commit sha is the fingerprint |
| `explainer.py` | delete | The explain agent is the engineer's own session |
| `skills/*` | change | grill-me writes `plan.md` to the shared dir; `explain-code` and `explain-review` written for this flow |
| `vscode/` | change | Sidebar views (Commits graph, Review, Explainer chat), diff with note threads, coder terminal on the right, background explain agent |
| `tests/` | change | Drop `test_ledger.py`; rewrite `test_verdict.py`; update `test_scaffold.py` module list and contract version |

The `explain hook` command is the `PreToolUse` hook: it reads the hook JSON on stdin and denies the call when
`scoping.md` changed since `seen`, or when the command runs `explain verdict` or `explain attest`.
