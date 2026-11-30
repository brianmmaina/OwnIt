# Changelog

## Unreleased

- Renamed from Explain to **OwnIt**: the `ownit` command and Python package, `.ownit/` config, `ownit.*` VS Code
  settings and commands, and `ownit-*` skills. Contract 4. `ownit init` upgrades a repository set up by Explain;
  finish or discard features started under Explain first.
- Merged the MVP1 work: the two-branch review loop, the planning interview and plan approval, the quiz redesign
  (true/false pre-flight checks, retests, signoff sized by first-try misses), Explain This on any code, Ponytail
  mode, chat flowcharts drawn with Pele, and a faster coder loop.
- Contract 5, from an adversarial review of the branch: the hook also catches `ownit --json verdict`, a quoted
  `ownit` and `config --set`, checks a heredoc with an unquoted tag whole, and the engineer's commands refuse inside
  the coder's worktree; a pre-flight pass that contradicts the recorded answers is refused; `ownit test <sha>` no
  longer reuses a narrowed `--here` run, reports a broken import as failed rather than "could not run", and tests
  the commit's own code under an editable install; a reject keeps the coder's uncommitted work and cleans the
  worktree; the chat no longer loads remote images; `ownit init` refuses when the install carries no skills.
- Tests: a contract test between the CLI and the extension's types, a webview harness, and the extension's unit
  tests in CI.
- Open-source files: CONTRIBUTING, Code of Conduct, SECURITY, issue and pull request templates, third-party notices.

## 0.1.0

- First private alpha for testers, installed from source with `installer/install.js`.
