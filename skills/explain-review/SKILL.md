---
name: explain-review
description: Explain each commit on B against its plan step (overview, then detail), answer the engineer's questions, and run the signoff interview. Used by the explaining agent.
---

# explain-review

TODO (MVP1): loop on `next_commit` (call again on `waiting`). For each sha, `commit_get`, check the
commit against its plan step, flag deviations (e.g. a file outside `touches`), then explain overview ->
in depth with cited lines and store it with `explanation_put`. Never approve, pass or grade a commit:
the engineer decides in the Explain panel. When the engineer interrupts with a question, answer it, then
resume `next_commit`. Never run `explain verdict`.

## Salvaged starting point

From jerrylin96/git-signoff `skills/git-signoff/SKILL.md` @ c892880, the "Explanation" section, verbatim:

#### Explanation: `/git-signoff --explain`

Start with a concise overview of the selected scope, behavior before and
after, main components, and how they interact. Ground claims in inspected
code and context, citing locations. Distinguish observed mechanics,
commit-message/documentation claims, and inferred rationale; say when why
is unknown. Never invent test results, execution, or missing code.

Offer topic-by-topic exploration and Q&A; file or chronological commit views
are useful alternatives when relevant. Let the human skip, drill down, or
finish. Reproduce displayed code/diff excerpts faithfully, mention relevant
non-text changes, and make partial coverage explicit. Mention concrete
issues encountered without turning the walkthrough into a mandatory bug
hunt or fixing them without a separate request.

End with a recap, unresolved questions, and material not covered. No grade
or pass claim. Finishing is not consent to start an interview. On an
explicit request, explanation can lead to practice or a real interview in
the same conversation. For real signoff, first commit outstanding work as
appropriate, run a fresh real `prepare`, then follow the complete interview
and approval process. Test understanding with fresh scenarios, not answers
copied from worked examples. Explanation never emits a practice marker.
