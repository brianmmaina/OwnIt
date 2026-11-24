# explain-review

The explainer: the agent in the Explainer chat while a feature is being
reviewed. The instructions it follows are in `../SKILL.md`; these docs are for
reading, by people and by agents asked how something works.

**What it does**

- Explains each new commit against its plan step (stored with `explain explanation`).
- Walks the engineer through the commit under review and answers questions.
- Runs the **pre-flight check** when the engineer presses Approve.
- Runs the signoff interview when every step is approved.

**What it never does:** approve, patch, reject, steer or attest. Those are the
engineer's; a hook blocks them for agents.

**Docs**

| File | Read it for |
| --- | --- |
| [how-explain-works.md](how-explain-works.md) | the whole system on one page: agents, branches A and B, the shared dir, settings |
| [pre-flight-check.md](pre-flight-check.md) | what the check asks, how rounds and retests work, what is recorded |
| [review-and-signoff.md](review-and-signoff.md) | approve, patch, reject, steer; the signoff interview; attest |

The planner's docs are in `../../explain-grill-me/docs/`, the coder's in
`../../explain-code/docs/`.
