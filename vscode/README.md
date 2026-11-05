# Explain (alpha)

Review code an AI agent writes, one commit at a time, and understand each one before it goes in.

You describe a feature and agree a plan in the **Explainer** chat. A coding agent (Claude Code) then
implements the plan in small commits on a work branch. For each commit, the explainer walks you through it
and checks your understanding, and you **approve**, **patch** or **reject** it. Only approved commits reach the
branch that becomes your pull request. At the end, a short interview and a signed record (git-signoff
compatible) go with the PR.

## Install

Save the `explain-vscode-<version>.tgz` file you were sent, then in a terminal, in the folder you saved it to:

```bash
npx ./explain-vscode-0.1.0.tgz
```

This needs Node.js (for `npx`). It installs Explain into VS Code; add `--insiders` for VS Code Insiders or
`--cursor` for Cursor. Then reload VS Code, open the folder of a git repository and click the Explain icon in the
activity bar. Explain is private: it is not on npm or the Marketplace, so please don't share the file.

If the installer can't find the `code` command, it tells you how to add it. Or install by hand with the
`explain-vscode-<version>.vsix` file: in VS Code **Extensions** view → `…` menu → **Install from VSIX…** → pick the
file.

The first time, Explain checks what it needs and offers a button for each missing piece:

| Needs | Why |
| --- | --- |
| Python 3.10 or newer | runs Explain's core (no packages to install). macOS's built-in `python3` is 3.9: the button installs a newer one |
| git | the branches and records |
| Claude Code, signed in | the command-line tool, on a Pro/Max plan or an API key (the Claude app alone is not enough). The planner, the coder and the explainer run on **your** account and count toward its limits |

## Try it

1. **New feature**: name it and describe what you want in the chat; answer its questions; **Approve plan**.
2. The coder starts in the terminal panel. Each commit appears in **Commits**; its diff opens in the middle.
3. Read every file to the end, then **Approve** (a short quiz in the chat comes first), **Patch** with a
   note, or **Reject** with a reason.
4. When every commit is approved: the sign-off interview, then **Attest and open PR**.

Use a fresh clone or a throwaway branch: setting Explain up commits `.explain/` and `.claude/` to the branch you
are on.

**Tests.** The explainer runs your tests at each commit, in a scratch copy of it. It guesses the command (`npm test`
and friends, `go test`, `cargo test`, or pytest with your `.venv`); if your project runs its tests another way, set
it under **Settings → Test command**. Install the project's dependencies in your checkout first.

## What goes where

- Your code, the plan and your chat messages go to Anthropic through Claude Code, under your own account and
  its settings, as with any Claude Code session. Explain has no server of its own.
- Explain writes inside your repository: `.explain/`, `.claude/settings.json` and `.claude/skills/` (committed
  when you set it up), and its records under `.git/explain/`. It pushes only when you attest.

## Report a problem

`…` menu on the **Commits** view → **Report a Problem**. It opens a filled-in report (versions, setup, the
feature's state, recent log) and copies it. Add what happened, check it holds nothing private, and send it
to the Explain team or open an issue.
