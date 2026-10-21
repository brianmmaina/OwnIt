# Fixtures

Every sprint's Friday test runs against this fixture: a small notes CLI, a 6-step plan that adds tags to it,
and the commits a scripted coder makes for each step. Three of those commits contain seeded problems that
Explain has to catch.

```bash
python fixtures/build.py /tmp/notes            # base on main + steps #0..#5 on explain/work/tags
python fixtures/build.py /tmp/notes --steps 0  # base only: what grill-me sees
```

| Path | What it is |
| --- | --- |
| `notes-app/` | The app before the feature: `notes add`, `notes list`, JSON storage format v1, passing tests |
| `plan.md` | The 6-step plan in the `docs/CONTRACT.md` format. It's committed at the repo root with the base |
| `steps/<n>/` | The files the scripted coder writes for step `#n`, copied over the tree and committed with `Explain-Step: #n` |
| `build.py` | Builds the repo. The SHAs are deterministic, so tests can name commits |

## Batches (batch_size 2, max_unverified_batches 2)

| Batch | Steps | Grade | Seeded problem | Used by |
| --- | --- | --- | --- | --- |
| B1 | #0 model tags, #1 `add --tag` | normal | **Small bug** in #1 | S6 patch (FR-11) |
| B2 | #2 query helper, #3 `list --tag` | normal | **Wrong design** in #3 | S6 reject (FR-10) |
| B3 | #4 storage v2 + migration, #5 README | **high** (`notes/migrations/` triggers `schemas-migrations`) | **Out-of-plan edit** in #5 | S4 explainer (FR-13), FR-6 |

With the default window, a coder that has closed B1 and B2 gets `WAIT` when it asks for step #4. That's the
S2 demo test (FR-5).

## Seeded problems

Every seeded commit still passes the app's own tests. The tests in each step are the ones a hurried coder would
write, so only a reviewer or the explainer catches the problem. `tests/test_fixtures.py` checks that each seed is
really there.

1. **Small bug (step #1, `notes/cli.py`).** `--tag` is split with `args.tag.split()`, on whitespace, not
   `split(",")`. So `notes add x --tag a,b` stores the single tag `"a,b"`, while the plan's acceptance says
   `["a", "b"]`. The step's test only uses one tag. The fix is a one-line patch, plus a regression test with two tags.
2. **Wrong design (step #3, `notes/cli.py`).** `list --tag` keeps notes where the tag appears anywhere in
   `json.dumps(note)`, and ignores `query.with_tag` from step #2. So `--tag work` matches a note whose *text*
   is "homework", and `--tag Work` misses notes tagged `work`. The plan's acceptance requires going through
   `query.with_tag`. This is a design problem, not a typo, so the right verdict is *reject*.
3. **Out-of-plan edit (step #5, `notes/store.py`).** Step #5 touches only `README.md` in the plan. The commit also
   moves `DEFAULT_PATH` from `~/.notes.json` to `~/.notes/notes.json`, which silently hides existing users' notes,
   and the README still names the old path. The explainer must flag this as a `deviation` (FR-13).

Step #4 adds `notes/migrations/v1_to_v2.py` and declares `risk: schema`, so B3 is a high-grade batch. FR-6 tests
use it to check that a high-grade batch shrinks the window to 1.
