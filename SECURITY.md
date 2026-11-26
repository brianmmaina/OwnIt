# Security

OwnIt runs coding agents on your machine, so a hole in it can matter. Please report one privately.

## Reporting a vulnerability

Use [GitHub's private vulnerability reporting](https://github.com/brianmmaina/explain/security/advisories/new). Do
not open a public issue. Include what you found, how to reproduce it, and what an attacker could do with it. We aim
to reply within a week.

## What counts

- A way for an agent to run a command the hook should refuse (`src/ownit/hook.py`), such as approving its own
  commits, attesting, or seeding a plan.
- A way for repository content (a plan, a commit, a file name) to run code or write outside the repository.
- The extension's webviews running script from a commit, an explanation or a chat message.

Bugs in an agent's own behavior (Claude Code) belong with its maker.

## Supported versions

Only the latest release on `main` gets fixes while OwnIt is in alpha.
