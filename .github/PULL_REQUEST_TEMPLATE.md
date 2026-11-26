## What and why

<!-- What this changes, and the issue it closes (Closes #n). -->

## How it was tested

- [ ] `ruff check . && pytest`
- [ ] `cd vscode && npm run compile && npm test`
- [ ] Webview harness or manual walkthrough, for changes to what the engineer sees (docs/TESTING.md)

## Checklist

- [ ] No new runtime dependency in the core
- [ ] `docs/CONTRACT.md` and both contract versions updated, if the CLI's JSON changed in a breaking way
- [ ] `docs/SALVAGE.md` updated, if a salvaged block changed
