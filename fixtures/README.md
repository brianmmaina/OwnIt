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

## Steps

| Step | What it adds | Seeded problem | The verdict it calls for |
| --- | --- | --- | --- |
| #0 | tags on the Note model | none | approve |
| #1 | `notes add --tag` | **Small bug** | patch (FR-11) |
| #2 | a query helper for tags | none | approve |
| #3 | `notes list --tag` | **Wrong design** | reject (FR-10) |
| #4 | storage v2 with a migration, `risk: schema` | none | approve |
| #5 | the README | **Out-of-plan edit** | patch; the explainer flags it (FR-13) |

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

Step #4 declares `risk: schema`, so the explain-review skill treats its commit as large (it gets a walkthrough check question).
