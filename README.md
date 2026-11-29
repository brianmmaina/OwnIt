<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/lockup-dark.png">
    <img src="docs/media/lockup-light.png" alt="OwnIt" width="360">
  </picture>
</p>

<h3 align="center">Understand every AI change before it's yours.</h3>

<p align="center">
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

## For developers

Review agent-written code one commit at a time, inside VS Code. A coding agent implements a plan in small
commits; an explaining agent walks you through each one and runs a short pre-flight check before you approve it; the coder can never
get more than N unreviewed commits ahead. Alpha. The flow is [docs/FLOW.md](docs/FLOW.md); the core/extension
interface is [docs/CONTRACT.md](docs/CONTRACT.md); the user guide is [vscode/README.md](vscode/README.md).

## Quick start

OwnIt was called Explain, which is why the repository is still `explain.git`.

```bash
git clone https://github.com/brianmmaina/explain.git
cd explain
node installer/install.js            # add --insiders or --cursor for those editors
```

Then reload VS Code, open the folder of a git repository and click the OwnIt icon in the activity bar. The first
time, OwnIt checks what it needs and offers a button for each missing piece. Then click **New feature**. The full
steps are in [Install](#install) below.

## Install

OwnIt installs from its source, so you (or your coding agent) can read every line before it runs.

**You need:** git, Node.js 16+ (for the build), Python 3.10+, VS Code (or VS Code Insiders, or Cursor), and
Claude Code signed in (`claude` on a Pro/Max plan or an API key).

```bash
git clone https://github.com/brianmmaina/explain.git
cd explain
node installer/install.js            # add --insiders or --cursor for those editors
```

`installer/install.js` (plain Node, no dependencies) does four things, in order:

1. **Checks** for Python 3.10+, git and Claude Code, and warns about any that is missing (the extension's first-run
   screen helps install them later).
2. **Finds the editor's command line** (`code`, `code-insiders` or `cursor`): on PATH, or where its installer puts
   it. If it cannot, it tells you how to add it.
3. **Builds the extension from this folder:** `npm ci` in `vscode/` (dependency versions pinned by
   `package-lock.json`), then `npm run package`, which type-checks and bundles the extension, copies the Python core
   and the skills into it, and writes `vscode/ownit-vscode-<version>.vsix`.
4. **Installs that VSIX** with `<editor> --install-extension ... --force`.

Then reload the editor and click the OwnIt icon. Nothing is published: the VSIX is built on your machine from
the code in front of you.

| Task | Command |
| --- | --- |
| Update | `git pull`, then `node installer/install.js` |
| Reinstall the last build without rebuilding | `node installer/install.js --no-build` |
| Uninstall | `code --uninstall-extension ownit.ownit-vscode` |

**First use in a project.** Open the project in VS Code and click the OwnIt icon. OwnIt checks what it needs,
then offers to set up the repository: it writes `.ownit/config.json`, Claude Code hooks and allow rules in
`.claude/settings.json`, and the three skills in `.claude/skills/`, and commits those files (the coder's worktree
only gets committed files). Its records live under `.git/ownit/`; it pushes only when you attest.

**Develop on the core or the extension:**

```bash
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e '.[dev]'                           # the `ownit` command, from this folder
ruff check . && pytest
cd vscode && npm install && npm test             # F5 in VS Code runs the extension from source
```

Built on [git-signoff](https://github.com/jerrylin96/git-signoff) by Jerry Lin (MIT).
