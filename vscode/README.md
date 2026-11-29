# OwnIt (alpha)

**Understand every AI change before it's yours.**

OwnIt runs an AI coding agent (Claude Code) inside VS Code, so you still build at agent speed. After each change, it
explains the code in plain words and asks you a few quick questions. A change becomes part of your project only once
you understand it. The agent can't race ahead: if too many changes are waiting for your review, it pauses.

[Website](https://brianmmaina.github.io/explain/) · [Docs](https://brianmmaina.github.io/explain/docs.html) ·
[Source code](https://github.com/brianmmaina/explain) · [Issues](https://github.com/brianmmaina/explain/issues)

![OwnIt in VS Code: commits to review on the left, the highlighted code in the middle, a pre-flight question in the chat](https://raw.githubusercontent.com/brianmmaina/explain/fb58cb1b0cf201c8abe74a5856fbf042a3a36e0d/docs/media/window-light.webp)

## How it works

1. **Plan.** Describe a feature in the chat. OwnIt asks how it should work and what could break, then drafts a
   step-by-step plan you approve.
2. **Build.** Claude Code works through the plan one small commit at a time, on its own branch.
3. **Understand.** OwnIt explains each commit, then runs a pre-flight check: a few true-or-false questions next to the
   code they're about. Get 80% right to pass; anything you miss is explained and asked again.
4. **Own.** **Approve**, **Patch** or **Reject**. Only approved commits reach the branch that becomes your pull request.

| Plan | Understand | Own |
| --- | --- | --- |
| ![The planning chat asks how the code works and saves a plan](https://raw.githubusercontent.com/brianmmaina/explain/fb58cb1b0cf201c8abe74a5856fbf042a3a36e0d/docs/media/grill-light.webp) | ![The chat explains a change and runs the pre-flight check](https://raw.githubusercontent.com/brianmmaina/explain/fb58cb1b0cf201c8abe74a5856fbf042a3a36e0d/docs/media/understand-light.webp) | ![Every step approved and on your branch](https://raw.githubusercontent.com/brianmmaina/explain/fb58cb1b0cf201c8abe74a5856fbf042a3a36e0d/docs/media/own-light.webp) |

## Features

- **AI code review, commit by commit:** the diff, a short summary, its impact and the test result in one panel.
- **Code explanations at your level:** student, domain scientist, software engineer, or your own setting.
- **Pre-flight checks** of whether you understood the change, not only whether you read it.
- **Explain This:** highlight any code, right-click, and get an answer on those lines. Reply to ask more. It works
  without a feature running, and during a pre-flight check it doesn't give the answer away.
- **A limit on the agent:** you choose how many unreviewed commits it may write before it waits.
- **Sign-off:** a short interview and a signed record
  ([git-signoff](https://github.com/jerrylin96/git-signoff) compatible) go with the pull request.

## What you need

| Needs | Why |
| --- | --- |
| Python 3.10 or newer | runs OwnIt's core (no packages to install). macOS's built-in `python3` is 3.9: OwnIt's button installs a newer one |
| git | the branches and records |
| Claude Code, signed in | the command-line tool, on a Pro/Max plan or an API key (the Claude app alone is not enough). The planner, the coder and the explainer run on **your** account and count toward its limits |

OwnIt checks for each one the first time you open it and offers a button for anything missing.

## Get started

1. Install OwnIt, open the folder of a git repository and click the OwnIt icon in the activity bar.
2. Let OwnIt set up the repository. Use a fresh clone or a throwaway branch: setup commits `.ownit/` and `.claude/` to
   the branch you are on.
3. Click **New feature**, describe it in the chat, answer the questions and **Approve plan**.
4. Open each commit, read every file to the end, then **Approve**, **Patch** with a note, or **Reject** with a reason.
5. When every commit is approved: the sign-off interview, then **Attest and open PR**.

**Tests.** The explainer runs your tests at each commit, in a scratch copy of it. It guesses the command (`npm test`
and friends, `go test`, `cargo test`, or pytest with your `.venv`); if your project runs its tests another way, set
it under **Settings → Test command**. Install the project's dependencies in your checkout first.

## Privacy and permissions

- OwnIt has no server of its own. Your code, the plan and your chat messages go to Anthropic through Claude Code, under
  your own account and its settings, as with any Claude Code session.
- **The coder runs Claude Code with `--permission-mode bypassPermissions`**, so it edits files and runs commands without
  asking you each time. It starts in a work folder under `.git/ownit/`, and an OwnIt hook denies it the approval
  commands that belong to you. This is not a sandbox: use OwnIt only on repositories you trust.
- OwnIt needs a trusted workspace. It writes `.ownit/`, `.claude/settings.json` and `.claude/skills/` (committed when
  you set it up), and its records under `.git/ownit/`. OwnIt itself pushes only when you attest.

## Report a problem

The `…` menu on the OwnIt view → **Report a Problem**. It opens a filled-in report and copies it. Add what happened,
check it holds nothing private, and [open an issue](https://github.com/brianmmaina/explain/issues).

## Install from source

To read the code before it runs: `git clone https://github.com/brianmmaina/explain.git`, then
`node installer/install.js` inside the `explain` folder (add `--insiders` or `--cursor` for those editors).

Built on [git-signoff](https://github.com/jerrylin96/git-signoff) by Jerry Lin. MIT license.
