# Explain

Review agent-written code one commit at a time, inside VS Code. A coding agent implements a plan in small
commits; an explaining agent walks you through each one and checks you understood it; the coder can never get
more than N unreviewed commits ahead. Alpha: the user guide is [vscode/README.md](vscode/README.md); the flow is
[docs/FLOW.md](docs/FLOW.md); the core/extension interface is [docs/CONTRACT.md](docs/CONTRACT.md).

## Develop

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
ruff check . && pytest
explain --version

cd vscode && npm install && npm run compile   # extension; F5 in VS Code runs it
cd vscode && npm run package                   # explain-vscode-<version>.vsix for testers (core bundled)
cd vscode && npm run package:npm               # also builds installer/explain-vscode-<version>.tgz (private; testers: npx ./<file>)
```

Built on [git-signoff](https://github.com/jerrylin96/git-signoff) by Jerry Lin (MIT).
