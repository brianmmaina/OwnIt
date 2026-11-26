# Testing Explain

There are four layers of tests. The first three are automated; the fourth is a person in VS Code.

| Layer | What it covers | Run it |
| --- | --- | --- |
| Core | The review loop end to end through the CLI on `fixtures/notes-app` (`tests/test_flow.py`), and every module on its own | `ruff check . && pytest` |
| Contract | The CLI's JSON has every field the extension's types in `vscode/src/cli.ts` declare, and both sides agree on the contract number (`tests/test_contract.py`) | part of `pytest` |
| Extension logic | Pure TypeScript: events, Explain This prompts | `cd vscode && npm ci && npm run compile && npm test` |
| Webviews | Every panel drawn by the real `media/views.js` on real CLI output, outside VS Code | below |
| Manual | The agents (Claude Code) and VS Code itself | the checklist below |

CI runs the first three on every pull request.

## Webview harness

```bash
python3 vscode/test/webview/make_states.py
cd vscode && npm run compile && python3 -m http.server 8765
```

Open <http://localhost:8765/test/webview/harness.html>. The links along the top switch screens (start, planning,
review, an unexplained commit, an approved commit, idle, chat, settings). What the page posts back to the extension
is in `window.posted` in the browser console. `make_states.py` builds the states from the CLI, so a change to the
core shows up here after re-running it.

## Manual walkthrough

Use this before a release, after a large merge, and as the script for a demo recording. Press F5 in VS Code
(launch config "Explain panel (dev)") and open a scratch copy of `fixtures/notes-app` that is a git repository:

```bash
cp -R fixtures/notes-app /tmp/notes && cd /tmp/notes && git init -q -b main && git add -A && git commit -qm "notes app"
```

Tick each item, and write down anything that breaks with what you clicked and what you saw.

**Setup**
- [ ] The Explain icon is in the activity bar and the sidebar opens on its own.
- [ ] Settings lists Python, Git and Claude Code with a tick or an install button.
- [ ] "Set up this repository" writes `.explain/config.json`, the hook in `.claude/settings.json` and the skills, and commits them.
- [ ] Picking an interview profile saves it (`.explain/profile.md`).

**Planning**
- [ ] Start a feature: the planning chat opens and grill-me asks one question about the codebase, then a few about the feature.
- [ ] The draft plan shows in the sidebar with steps, "done when" and risks.
- [ ] Approve the plan: the feature is seeded and the coder's terminal starts.

**Coding and review**
- [ ] The coder commits step #0; it appears on the graph on lane A and the explainer writes its explanation.
- [ ] The Review panel shows files, summary, impact and tests; Approve stays locked until every file is scrolled to the end.
- [ ] Approve: the pre-flight check asks its true/false questions, one card at a time, and says where to look after each answer.
- [ ] Passing it moves the commit to lane B.
- [ ] Patch with a note: the coder fixes it next, and the fix commit is reviewed on its own.
- [ ] Reject with a reason: the commit fades from the graph and the coder redoes the step.
- [ ] Ponytail mode in Settings (lite, full, ultra, off) is saved to the repository's config.

**Explaining**
- [ ] Select code in any file, then Explain This: the answer appears as a box at those lines.
- [ ] Ask About This… with a question: same, with the question answered.
- [ ] Ask the chat for a flowchart: it draws as a diagram, not as code.
- [ ] General chats work with no feature started, and show up in the chat list.

**Signoff**
- [ ] After the last step, the signoff card shows first-try misses and sizes the interview (none, refresher or full).
- [ ] The interview runs in the chat and its summary is recorded.
- [ ] Attest and Open PR stamps B, writes the git note and opens the pull request (or stays local with no remote).
