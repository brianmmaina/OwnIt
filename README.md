# Explain

Review agent-written code batch by batch, inside VS Code. A coding agent implements a plan in small
batches; an explaining agent walks you through each one; the coder can never get more than N unverified
batches ahead.

Status: scaffold (week 0). Most modules are documented stubs; salvaged git-signoff code is listed in
`docs/SALVAGE.md`.

## Develop

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
ruff check . && pytest
explain --version

cd vscode && npm install && npm run compile   # extension
```

Built on [git-signoff](https://github.com/jerrylin96/git-signoff) by Jerry Lin (MIT).
