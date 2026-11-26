# The pre-flight check

A short check that runs when the engineer presses **Approve**, before the
approval counts. It checks that the engineer understands the commit they are
approving.

(Older versions called it the "quiz". The CLI command `explain quiz`, the
record files `quiz/<sha>.json` and the settings `require_quiz` and
`quiz_questions` keep that name so nothing breaks.)

## What it asks about

The explainer compares the engineer's own picture (the Spec in `scoping.md`,
their patches, rejects and steers, and `explain engineer` notes) with what the
commit touches, and asks where that picture is thin, wrong or silent.

Questions go narrow to broad: about 40% on a single function (`function`), 40%
on a file or how pieces connect (`file`), and the last one on the whole commit
(`commit`). Each one first explains, then says where to look, then asks.

## How a round works

1. While the engineer reads the commit, the explainer prepares the round in
   the background (on the `explain.quizModel` model if one is set).
2. On Approve, the panel asks the questions one at a time: the explanation and
   highlighted lines open at the code, the true/false statement shows in the
   chat. Each answer can carry how sure they are and a "why".
3. After the last answer the explainer scores the round:
   - **80% or more** passes; the approval goes through.
   - **51-79%**: it explains each miss, then retests only the misses with one
     multiple-choice question each.
   - **50% or less**: it walks through the whole commit again, then asks a
     fresh round.
4. A retest also needs 80%. After two failed retests the check is recorded as
   failed and the engineer can patch, reject, or ask before trying again.

`quiz_questions` (default 5, 3 to 10) sets the size of the first round.
`require_quiz: false` turns the check off for a repository; `explain verdict
--force` approves without it.

## What is kept

- `quiz/<sha>.json` in the shared dir: every round, question, answer and the
  result.
- `quiz-log.md` next to it: the same, as a readable page.
- `explain engineer` notes: at most three lines per commit on what the
  engineer understands well or not, so later checks skip what is solid.
- The attestation note lists each commit's check ("Pre-flight check: pass (5
  asked, 1 missed)").

The signoff interview at the end is sized by the first-round misses
(`explain quiz-misses`): no misses means no signoff questions.
