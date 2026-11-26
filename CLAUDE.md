# OwnIt: notes for coding agents

- Core is Python 3.10+, standard library only. Never add a runtime dependency.
- Every git call goes through `ownit.gitops.GitRepo`; every failure is an `OwnItError` with an exit code.
- Salvaged blocks are fenced by `# --- salvaged ... ---`; keep the fence when editing and update `docs/SALVAGE.md`.
- `docs/CONTRACT.md` is the interface between core and extension; change it only with a version bump.
- Run `ruff check . && pytest` before every push.
