<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/lockup-dark.png">
    <img src="docs/media/lockup-light.png" alt="OwnIt" width="360">
  </picture>
</p>

<h3 align="center">Understand every AI change before it's yours.</h3>

<p align="center">
  <a href="https://marketplace.visualstudio.com/items?itemName=ownit.ownit"><img src="https://vsmarketplacebadges.dev/version-short/ownit.ownit.svg" alt="VS Code Marketplace version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT license"></a>
</p>

<p align="center">
  <a href="https://marketplace.visualstudio.com/items?itemName=ownit.ownit">VS Code Marketplace</a> ·
  <a href="https://brianmmaina.github.io/explain/">Website</a> ·
  <a href="https://brianmmaina.github.io/explain/docs.html">Docs</a> ·
  <a href="#quick-start">Quick start</a>
</p>

OwnIt runs an AI coding agent for you, so you still build at agent speed. After each change, OwnIt explains what it
does in plain words and asks you a few quick questions. A change becomes part of your project only once you
understand it. The agent can't race ahead of you: if too many changes are waiting for your review, it pauses until
you catch up.

## See it in a minute

<!--
  Teaser video goes here. GitHub only plays videos uploaded through its own editor:
  edit this file on github.com, drag the .mp4 into the editor, and GitHub inserts a
  https://github.com/user-attachments/assets/... link on its own line. Replace this
  comment and the screenshot below with that line.
-->

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/window-dark.webp">
  <img src="docs/media/window-light.webp" alt="OwnIt in VS Code: the list of changes and the review panel on the left, a pre-flight question on the highlighted code">
</picture>

## How it works

1. **Plan.** Before any code, OwnIt asks you in the chat what you want to build and how it should work, lists what
   could break, and drafts a step-by-step plan you approve.
2. **Build.** Your coding agent works through the plan one small change at a time, on its own branch. Claude Code
   today.
3. **Understand.** For each change, OwnIt explains what it does, then runs a pre-flight check: a few true-or-false
   questions next to the code they're about. Get 80% right to pass; anything you miss is explained again.
4. **Own.** Only changes you've validated reach your branch. If you fall behind, the agent waits.

<table>
  <tr>
    <th>Plan</th>
    <th>Understand</th>
    <th>Own</th>
  </tr>
  <tr>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/grill-dark.webp"><img src="docs/media/grill-light.webp" alt="The planning chat asks how the code works today and what could break, then saves a plan"></picture></td>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/understand-dark.webp"><img src="docs/media/understand-light.webp" alt="The chat explains what changed, then runs the pre-flight check"></picture></td>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/own-dark.webp"><img src="docs/media/own-light.webp" alt="Every step approved and on your branch"></picture></td>
  </tr>
</table>

## Features

- **Review commit by commit.** The diff, a short summary, its impact and the test result, in one panel.
- **Explanations at your level.** Student, domain scientist, software engineer, or your own setting.
- **Pre-flight checks.** Questions about what the code does, so approving means you understood it.
- **Explain This.** Highlight any code, right-click, and get an answer on those lines. Reply to ask more.
- **A limit on the agent.** You choose how many unreviewed commits it may write before it waits.
- **Sign-off.** A short interview and a signed record
  ([git-signoff](https://github.com/jerrylin96/git-signoff) compatible) go with your pull request.

## Quick start

OwnIt is in alpha and works with Claude Code today.

1. Install [OwnIt from the VS Code Marketplace](https://marketplace.visualstudio.com/items?itemName=ownit.ownit), or
   run:

   ```bash
   code --install-extension ownit.ownit
   ```

2. Open the folder of a git repository and click the OwnIt icon in the activity bar. Use a fresh clone or a throwaway
   branch the first time. OwnIt checks what it needs and offers a button for each missing piece.
3. Click **New feature**, describe it in the chat, answer the questions and **Approve plan**.
4. Open each commit, read every file to the end, then **Approve**, **Patch** or **Reject** it.
5. When every commit is approved, do the sign-off interview, then **Attest and open PR**.

The full guide is [vscode/README.md](vscode/README.md), and the [docs](https://brianmmaina.github.io/explain/docs.html)
cover every setting.

## Install

**You need:** VS Code, git, Python 3.10+, and Claude Code signed in (`claude` on a Pro/Max plan or an API key). The
planner, the coder and the explainer run on your own Claude account and count toward its limits.

### From the Marketplace

Search for **OwnIt** in the Extensions view, or run `code --install-extension ownit.ownit`. VS Code handles updates.

### From source

Read every line before it runs, or install into VS Code Insiders or Cursor. This also needs Node.js 16+, for the build.
OwnIt was called Explain, which is why the repository is still `explain.git`.

```bash
git clone https://github.com/brianmmaina/explain.git
cd explain
node installer/install.js            # add --insiders or --cursor for those editors
```

Then reload the editor. The installer checks for what OwnIt needs, builds the extension from this folder (dependency
versions pinned by `package-lock.json`), writes `vscode/ownit-<version>.vsix` and installs it.
[installer/README.md](installer/README.md) has the details.

### Update and uninstall

| Task | Marketplace | From source |
| --- | --- | --- |
| Update | VS Code updates it | `git pull`, then `node installer/install.js` |
| Reinstall the last build without rebuilding | not needed | `node installer/install.js --no-build` |
| Uninstall | `code --uninstall-extension ownit.ownit` | `code --uninstall-extension ownit.ownit` |

If you installed a build from before the rename, uninstall it first:
`code --uninstall-extension ownit.ownit-vscode`.

## Privacy and permissions

- OwnIt has no server. Your code, the plan and your chat messages go to Anthropic through Claude Code, under your own
  account, as with any Claude Code session.
- **The coder runs Claude Code with `--permission-mode bypassPermissions`**, so it edits files and runs commands without
  asking you each time. It starts in a work folder under `.git/ownit/`, and an OwnIt hook denies it the approval
  commands that belong to you. This is not a sandbox: use OwnIt only on repositories you trust.
- Setting up a repository writes `.ownit/config.json`, Claude Code hooks and allow rules in `.claude/settings.json`,
  and OwnIt's skills in `.claude/skills/`, and commits those files, because the coder's worktree only gets committed
  files. Records live under `.git/ownit/`. OwnIt itself pushes only when you attest.

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Contributing

Issues and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers setup, the rules the code follows and
how to send a change. The design is in [docs/FLOW.md](docs/FLOW.md), and the interface between the core and the
extension is in [docs/CONTRACT.md](docs/CONTRACT.md).

```bash
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e '.[dev]'                           # the `ownit` command, from this folder
ruff check . && pytest
cd vscode && npm install && npm test             # F5 in VS Code runs the extension from source
```

## License

[MIT](LICENSE). Built on [git-signoff](https://github.com/jerrylin96/git-signoff) by Jerry Lin (MIT). Third-party
notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
