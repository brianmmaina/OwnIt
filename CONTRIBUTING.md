# Contributing to OwnIt

Thanks for helping. OwnIt is a VS Code extension backed by a small Python core: the core keeps the review state in
git, and the extension draws it and starts the agents. This page covers setting up, the rules the code follows, and
how to send a change.

## Set up

You need git, Python 3.10+, Node.js 18+ and VS Code. Claude Code is only needed to run the agents by hand.

```bash
git clone https://github.com/brianmmaina/explain.git ownit && cd ownit
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e '.[dev]'                            # the `ownit` command, from this checkout
cd vscode && npm ci && npm run compile
```

Open the repository in VS Code and press F5 ("OwnIt panel (dev)") to run the extension from source in a second
window. Set `ownit.pythonPath` to your virtualenv's Python there, so the panel runs the core you are editing.

## Where things are

| Path | What |
| --- | --- |
| `src/ownit/` | The core and the `ownit` CLI. One module per job; `cli.py` maps each subcommand to one. |
| `vscode/src/` | The extension. `cli.ts` runs the core, `agent.ts` runs Claude Code sessions, `extension.ts` wires it up. |
| `vscode/media/` | The webviews (`views.js`, `views.css`), drawn from whatever state the extension posts. |
| `skills/` | The Claude Code skills `ownit init` copies into a repository: planning, coding, review. |
| `docs/` | `FLOW.md` (the design), `CONTRACT.md` (core ↔ extension), `TESTING.md`, `SALVAGE.md`. |
| `fixtures/` | The notes app the tests and the harness run the review loop on. |

## Rules the code follows

- **The core is standard library only.** Never add a runtime dependency to `pyproject.toml`. Dev tools are fine.
- **Every git call goes through `ownit.gitops.GitRepo`**, and every failure is an `OwnItError` with an exit code
  from `ownit.errors`.
- **`docs/CONTRACT.md` is the interface between the core and the extension.** Adding an optional field is fine.
  Renaming, removing or changing the meaning of one bumps `CONTRACT_VERSION` (`src/ownit/__init__.py`) and
  `CONTRACT` (`vscode/src/cli.ts`) together. `tests/test_contract.py` checks the CLI's JSON against the types in
  `cli.ts`, so update both sides in the same change.
- **Code taken from git-signoff is fenced** by `# --- salvaged ... ---` comments. Keep the fence when you edit
  inside it, and update `docs/SALVAGE.md`.
- Write for the reader: short functions, names that say what they hold, comments for the why.

## Test

```bash
ruff check . && pytest                             # core, contract and the review loop end to end
cd vscode && npm run compile && npm test           # extension logic
```

Both run in CI on every pull request. For a change to a panel, also check it in the webview harness, and for a
change to what the engineer sees or does, run the matching part of the manual walkthrough. Both are described in
[docs/TESTING.md](docs/TESTING.md). Add a test with every fix, at the lowest layer that would have caught it.

## Send a change

1. Open an issue first for anything bigger than a small fix, so we can agree on the approach.
2. Branch from `main`, keep the change to one topic, and commit in steps that each build and pass the tests.
3. Write commit messages as a short summary line, a blank line, then what changed and why.
4. Open a pull request using the template, and say how you tested it.

By contributing you agree that your contribution is licensed under the MIT License (see [LICENSE](LICENSE)), and
to follow the [Code of Conduct](CODE_OF_CONDUCT.md).
