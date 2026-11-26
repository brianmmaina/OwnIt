# Review, verdicts and signoff

## Reviewing a commit

Commits are reviewed strictly in order, oldest first. For each one the panel
shows the explanation (summary, acceptance chip, tests, files) and opens the
diff with the explanation's Notes pinned to the changed lines. The explainer
in the chat gives a short walkthrough and answers questions.

**Approve** unlocks only after every changed file has been scrolled to its end.
Patch and Reject work at once.

## The verdicts

| Verdict | What happens |
| --- | --- |
| **Approve** | runs the pre-flight check; on a pass, B moves to the commit |
| **Patch** | the note becomes an Open entry in `scoping.md` (`### S3 patch #3 <sha>`); the coder writes a fix commit, reviewed like any other. B cannot pass the patched commit until the fix is approved |
| **Reject** | needs a reason (`misread-plan`, `approach`, `bug`, `scope`, `quality`, `other`) and a note. A is reset to before the commit, the coder redoes the step and waits until the redo is approved. The rejected commits are kept under `refs/explain/rejected/` |
| **Steer** | a standing instruction for the coder, not tied to a commit |

Every patch, reject and steer is written to `scoping.md` by the core. The coder notices a change
before its next tool call (the hook denies that call and tells it to run
`explain next`).

A fix or redo commit names the entry it answers with an `Explain-Resolves: S3`
trailer; approving it moves the entry to Resolved.

## Signoff

When every plan step is approved, B equals A and nothing is open, the panel
sends "Ready to sign off." The explainer sizes the interview by the pre-flight
checks' first-round misses (`explain quiz-misses`):

| Size | When | Interview |
| --- | --- | --- |
| `none` | no first-round misses | no questions |
| `refresher` | at most 3 misses and at most 20% | one question per miss |
| `full` | more | a full round on the missed areas |
| `unknown` | no answers logged | 1-3 questions by the size of the feature |

It records the result with `explain interview`, including the trade-offs and
risks the engineer acknowledged.

## Attest

`explain attest` (the engineer's button, never an agent's) writes an
attestation commit on B whose tree equals its parent's, so the PR diff is only
the feature. Its message is a git-signoff GSA v1.0 stamp (`Signoff-*` trailers)
plus Explain's own `Explain-*` trailers. A git note (`refs/notes/explain`)
holds the full record: the plan, the final `scoping.md`, every explanation,
verdict and pre-flight check, and the interview. Then it pushes B and the notes
and opens the PR to the target branch.
