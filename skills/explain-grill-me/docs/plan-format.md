# plan.md

The plan the planner writes and the engineer approves. It lives in the
feature's shared dir; `explain plan check <path>` validates it; on approval
`explain seed` copies it verbatim into the Plan section of `scoping.md`, where
the coder reads it. The full grammar is `docs/CONTRACT.md` section 1.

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

## Rules

- A step is `## #<n> <title>`, numbered `#0, #1, ...` in order with no gaps.
- Each step is one commit.
- Fields are `- key: value` lines:

| Key | Required | Value |
| --- | --- | --- |
| `intent` | yes | one line: why the step exists |
| `touches` | no | comma-separated repo-relative paths |
| `acceptance` | no | one line: how a reviewer knows it works |
| `depends-on` | no | comma-separated `#n` (earlier steps only, no cycles) |
| `risk` | no | one of the values below |

## Risk values

A step with a `risk` is treated as large in review: the walkthrough asks a
check question, and the explainer weighs it in the pre-flight check.

| `risk` | For a step that touches |
| --- | --- |
| `auth` | authentication, authorization, permissions, secrets or cryptography |
| `schema` | database schemas, migrations or a storage format |
| `public-api` | a public API or an exported interface contract |
| `science` | scientific computation, numerical methods or physical constants |
| `blast-radius` | more than 5 files or 200 lines of executable code |

## How many steps

The fewest steps that each make sense to review on their own, because every
step costs the engineer a review and a pre-flight check. Split where the kind
of risk changes, not by file. A mechanical change (rename, move, version bump)
is one step however many files it touches. Typical sizes: a small change 1
step, a rename or migration 2-3, a new feature 3-5.

## After approval

The plan is fixed once seeded. Changes after that go through review: a patch
or reject on a commit, or a steer (a standing instruction). Each one is added
to `scoping.md`.
