# OwnIt website text

Updated 2026-11-25. Pulled from the live pages.

## Home page

An AI coding agent that keeps you in the loop

# Understand every AI change before it's yours.

OwnIt runs an AI coding agent for you, so you still build at agent speed. After each change, OwnIt explains what it does in plain words and asks you a few quick questions. A change becomes part of your project only once you understand it.

The agent can't race ahead of you. If too many changes are waiting for your review, it pauses until you catch up. You decide how many.

Install the VS Code extension

Install from GitHub

Developer.

Code reviewer.

Interviewer.

These are not three separate tools.

It writes your code, walks you through it, and checks that you get it.

developer

code reviewer

interviewer

True or false? Notes saved before this change lose their tags.

Human validated

3 of 3 questions right

The big picture

### Your agent writes the code. You stay the author.

Code you don't understand is fast today, but slow later. When it breaks at some point, you have to learn it anyway, under pressure. OwnIt has you learn it now, one small change at a time, while it is fresh.

- 1 Plan. Before any code, OwnIt asks you in the chat what you want to build and how it should work, lists what could break, and drafts a step-by-step plan you approve.

- 2 Build. Your coding agent works through the plan one small change at a time, on its own branch. Claude Code today, more agents to come.

- 3 Understand. For each change, OwnIt explains in the chat what it does, then checks that you understood it.

- 4 Own. Only changes you've validated reach your branch. If you fall behind, the agent waits.

How it works

### One change, from AI-written to human validated

Scroll through it. These are OwnIt's real panels, running on a sample notes app.

- The agent writes a change.One step at a time. When too many changes are waiting for you, it stops. You set the limit.

- OwnIt explains it.A short summary of what changed and why. Like terms of service, you scroll to the end of every changed file before you can approve it.

- A pre-flight check.A few true-or-false questions in the chat, right next to the code they're about. Get 80% right to pass. Anything you miss gets explained again.

- Human validated.The change gets added to your branch, and the agent moves on to the next step.

The presentation

### See OwnIt run, start to finish

### Read it. Get it. Own it.

Install it as a VS Code extension, or from GitHub with one command. Works with Claude Code today.

Install the VS Code extension

Install from GitHub

## Docs page

Docs

# From install to your first validated change.

01

### What you need

Four things, all free to try.

Requirements

- VS Code. VS Code Insiders and Cursor work too.

- git.

- Python 3.10 or newer. It runs OwnIt's core; nothing else to install.

- Claude Code, signed in, on a Pro or Max plan or with an API key. The planner, the coding agent and the explainer all run on your own account.

OwnIt checks for each one the first time you open it, and offers a button for anything missing.

02

### Install

Two ways in. Pick one.

Extension (quickest). Open the Extensions view, search OwnIt, click Install. Or run:

From GitHub (read the code first). Needs Node.js 16 or newer.

Add --insiders or --cursor for those editors. Then reload and click the OwnIt icon.

03

### Set up a project

One click, a few small files.

Added to your repository

.ownit/config.jsonyour project settings

.claude/settings.jsonhooks and permissions for Claude Code

.claude/skills/OwnIt's skills

Open a git repository and click the OwnIt icon. OwnIt offers to set it up and saves what it adds to your repository. Try it first on a fresh clone or a throwaway branch.

04

### Your first feature

Plan, Build, Understand, Own.

- Plan. Click New feature and describe it in the chat. OwnIt asks what you want to build, how the code works and what could break, then drafts a plan you approve.

- Build. The coding agent works through the plan one small change at a time, on its own branch.

- Understand. Open a change, read every changed file to the end, then answer the pre-flight check.

- Own. Approve, Patch or Reject. Approved changes get added to your branch.

05

### The pre-flight check

A few questions before a change is yours.

- A few true-or-false questions about the change, in the chat, with the code they're about highlighted.

- For each answer, pick how sure you are: guess, fairly sure or sure. It tells OwnIt what to explain again: a right answer that was only a guess is shaky, and a wrong answer you were sure of is a misunderstanding, so it gets the most attention.

- Pass with 80% of the questions right.

- A miss turns into an open question and a short retest.

- You choose how many questions each check asks.

06

### Ask about any code

Highlight, right-click, ask.

Pick Explain This, or Ask About This… to type your own question. The answer appears on those lines and you can reply with a follow-up. It works even when no feature is running, and during a pre-flight check it never gives the answer away.

07

### Project settings

Saved per repository, in .ownit/.

Target branch

Where the pull request goes. Default: your repository's default branch.

How far ahead

Unreviewed changes the agent may write before it waits (1 to 10).

Questions per check

3 to 10, default 5. 80% right passes.

Ponytail

How strictly changes stay minimal: lite, full, ultra or off.

Test command

The command OwnIt uses to run your tests after each change. Leave it empty and OwnIt picks one for your project (npm test, pytest, go test, cargo test).

08

### Your settings

Saved for you, in every repository.

Who you are

Student, domain scientist, software engineer or custom.

Detail

Brief, standard and detailed explanations.

Familiarity

New to the codebase, familiar, or know it well.

Walkthrough

Walk you through each change as it comes up.

Models

Pick the model for the coder, the explainer and the pre-flight questions.

09

### Privacy

No OwnIt server. Ever.

Your repository.ownit/ · .git/ownit/

Claude Codeyour account, your settings

Anthropic

✕ No OwnIt server

- Your code, the plan and your messages go to Anthropic through Claude Code, under your own account, like any Claude Code session.

- OwnIt writes only inside your repository, and pushes only when you open the pull request.

10

### Update, uninstall, report

Housekeeping.

Update

The extension updates itself. From GitHub: git pull, then node installer/install.js.

Uninstall

code --uninstall-extension ownit.ownit-vscode

Report a problem

Commits view → … → Report a Problem. It fills in a report for you to check and send.

### Read it. Get it. Own it.

Install the VS Code extension

Install from GitHub
