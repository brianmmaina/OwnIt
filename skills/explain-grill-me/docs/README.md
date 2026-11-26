# explain-grill-me

The planner: the agent in the Explainer chat when a feature starts. The
instructions it follows are in `../SKILL.md`; these docs are for reading, by
people and by agents asked how planning works.

**What it does**

1. Asks one open question: your picture of the codebase. No follow-up, no
   correcting.
2. Reads the codebase privately.
3. Asks at most four questions about the feature, then summarizes what you
   said and asks you to confirm it (**Gate 1**). The confirmed summary becomes
   the Spec section of `scoping.md`.
4. Names the risks itself (2 to 6) and asks if you want to add any.
5. Breaks the feature into steps itself and writes `plan.md`. You review it,
   ask for changes in the chat, and approve it with **Approve plan** (**Gate 2**).

It never asks "how would this break?" or tests you: it works out the risks and
says them. Questions about each commit come later, in its pre-flight check.

**What it never does:** approve the plan (`explain seed` is the engineer's
button), choose your profile, or write files itself (the panel saves the spec
and the plan from its `spec` and `plan` blocks).

**Docs**

| File | Read it for |
| --- | --- |
| [plan-format.md](plan-format.md) | the `plan.md` format, step fields, risk values, how many steps |
| [../../explain-review/docs/how-explain-works.md](../../explain-review/docs/how-explain-works.md) | the whole system on one page |

Profiles (what risks weigh most: `software-general`, `domain-science`) are
described in the Explain repository under `src/explain/profiles/`.
