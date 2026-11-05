// Explain VS Code extension (MVP1, contract 3). Layout: the Explain sidebar on the left (Commits graph, Review,
// Explainer chat), diffs in the middle, the coder's Claude Code terminal on the right. The extension runs the
// `explain` CLI for everything it shows or records; the explainer is a background Claude Code session.
import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";
import * as c from "./cli";
import { Notes, GitFiles, openAll, openFile, SCHEME } from "./diff";
import { agent, bundled, check, checked, setup } from "./core";
import { Explainer } from "./explainer";
import { ChatPanel, SettingsPanel, View } from "./views";

const POLL_MS = 3000;
const CODER = "Explain: coder";

let context: vscode.ExtensionContext;
let status: c.Status | undefined;
let selected: string | undefined; // the commit the Review view shows; undefined = the next to review
let shown: { key: string; show: c.Show; html: string } | undefined;
let lastPoke = "";
let interviewDue = false; // every commit was just approved; start the interview once the explainer is free
let openNext = false;
let lastPresented: string | undefined; // the commit whose explanation the chat showed last
let doomed: string[] = []; // commits a reject being typed would drop, highlighted in the graph
let draft: { id: number; sha: string; action: "patch" | "reject"; text: string } | undefined; // from the chat
let coderSeen = ""; // the coder.json timestamp already announced // open the shown commit's diff in the middle once it is loaded (after a click or a verdict)
let wasDone: boolean | undefined; // undefined until the first status, so a reload does not restart the interview
let starting = false; // the sidebar shows the Start flow (new or continue), even while a feature is selected
let quizzing: { sha: string; since: string | null } | undefined; // Approve was pressed: the quiz runs in the chat

let commitsView: View;
let reviewView: View;
let chatView: ChatPanel;
let settingsView: SettingsPanel;
let planningBusy = false; // the last busy state the planning view was drawn with
let explainer: Explainer;
let notes: Notes;
let statusBar: vscode.StatusBarItem;

async function render(markdown: string): Promise<string> {
  try {
    return await vscode.commands.executeCommand<string>("markdown.api.render", markdown);
  } catch {
    return `<pre>${markdown.replace(/[&<>]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[ch]!)}</pre>`;
  }
}

function nextToReview(): string | undefined {
  return status?.pending.find((row) => row.verdict === null)?.commit;
}

// --- state → views --------------------------------------------------------------------------------

async function refresh(): Promise<void> {
  if (!(await isRepo())) {
    // Not a git repository (or no folder open): say so plainly and offer to set git up, not a raw git error.
    status = undefined;
    commitsView.post({ type: "noRepo", folder: vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? null });
    commitsView.badge(0, "");
    reviewView.post({ type: "empty" });
    statusBar.hide();
    return;
  }
  const feature = await c.currentFeature(context.workspaceState);
  if (!feature || starting) {
    status = undefined;
    let features: c.FeatureInfo[] = [];
    let profile: c.Profile | null = null;
    let config: c.Config | null = null;
    try {
      features = (await c.cli<{ features: c.FeatureInfo[] }>(["features"])).features;
      profile = await c.cli<c.Profile>(["profile"]);
      config = await c.cli<c.Config>(["config"]);
    } catch (err) {
      commitsView.post({ type: "error", message: (err as Error).message });
      return;
    }
    commitsView.post({ type: "start", features, profile, config, current: feature ?? null, missing: missing() });
    commitsView.badge(0, "");
    reviewView.post({ type: "empty" });
    statusBar.hide();
    return;
  }
  if (!(await c.seeded(feature))) {
    status = undefined;
    let draft: c.Draft | null = null;
    try {
      draft = await c.cli<c.Draft>(["plan", "show", "--feature", feature]);
    } catch (err) {
      draft = { feature, plan: null, spec: false, error: (err as Error).message };
    }
    commitsView.post({ type: "planning", feature, draft, running: explainer.running && explainer.role === "planner",
      busy: explainer.busy, activity: explainer.activity, missing: missing() });
    commitsView.badge(draft.plan ? 1 : 0, draft.plan ? "The plan is ready for your approval" : "");
    reviewView.post({ type: "empty" });
    statusBar.text = draft.plan ? "$(checklist) Explain: approve the plan" : "$(comment-discussion) Explain: planning";
    statusBar.command = "explain.commits.focus";
    statusBar.show();
    return;
  }
  try {
    status = await c.cli<c.Status>(["status", "--feature", feature]);
  } catch (err) {
    commitsView.post({ type: "error", message: (err as Error).message });
    return;
  }
  if (selected && !status.history.some((row) => row.commit === selected)) {
    selected = undefined; // rejected away
  }
  postCommits();
  const waiting = status.pending.filter((row) => row.verdict === null).length;
  statusBar.text = status.coder
    ? "$(bell-dot) Explain: the coder is asking permission"
    : status.done ? "$(pass) Explain: ready to sign off" : `$(eye) Explain: ${waiting} to review`;
  statusBar.command = status.coder ? "explain.showCoder" : "explain.commits.focus";
  commitsView.badge(
    waiting + (status.coder ? 1 : 0),
    status.coder ? "The coder is asking permission" : `${waiting} commit${waiting === 1 ? "" : "s"} to review`,
  );
  announceCoder(status.coder);
  statusBar.show();
  try {
    if (await checkQuiz()) {
      status = await c.cli<c.Status>(["status", "--feature", feature]); // the approval moved B
      postCommits();
    }
  } catch (err) {
    vscode.window.showErrorMessage(`Explain: ${(err as Error).message}`);
  }
  await postReview();
  automate(feature);
}

function postCommits(): void {
  commitsView.post({
    type: "state",
    status,
    selected: selected ?? nextToReview(),
    doomed,
    allowRule: status?.coder ? allowRule(status.coder.tool, status.coder.command) : null,
  });
}

/** One notification each time the coder starts waiting on a permission prompt (the hook writes coder.json). */
function announceCoder(coder: c.Status["coder"]): void {
  if (!coder || coder.t === coderSeen) {
    return;
  }
  coderSeen = coder.t;
  vscode.window.showWarningMessage(`Explain: ${coder.message}`, "Show the coder").then((pick) => {
    if (pick) {
      vscode.commands.executeCommand("explain.showCoder");
    }
  });
}

async function postReview(): Promise<void> {
  if (!status) {
    return;
  }
  const sha = selected ?? nextToReview();
  const row = status.history.find((r) => r.commit === sha);
  if (!sha || !row) {
    reviewView.post({
      type: status.done ? "signoff" : "idle",
      progress: status.progress,
      coder: status.coder,
      interview: status.interview,
      busy: explainer.busy,
      running: explainer.running,
    });
    return;
  }
  const key = `${sha}:${row.explained}:${row.verdict}:${row.quiz}`;
  if (shown?.key !== key) {
    const show = await c.cli<c.Show>(["show", sha, "--feature", status.feature]);
    const html = show.explanation ? await render(show.explanation) : "";
    shown = { key, show, html };
  }
  const waiting = status.pending.filter((r) => r.verdict === null);
  const later = status.pending.slice(status.pending.findIndex((r) => r.commit === sha) + 1);
  reviewView.post({
    drops: later.map((r) => ({ commit: r.commit, step: r.step })),
    draft: draft?.sha === sha ? draft : undefined,
    entry: row.resolves ? status.open.find((e) => e.id === row.resolves) : undefined,
    type: "commit",
    show: shown.show,
    html: shown.html,
    row,
    isNext: sha === nextToReview(),
    position: waiting.findIndex((r) => r.commit === sha) + 1,
    total: waiting.length,
    read: [...readFiles(sha)],
    quizzing: quizzing?.sha === sha,
  });
  if (openNext) {
    openNext = false;
    await openCommit(shown.show);
  }
}

/** The commit's diff in the middle: every changed file in its own tab, like the pages of a terms of service.
 * Approve unlocks once the engineer has scrolled each one to its end (see markRead). Opened last to first, so
 * the first file is in front. */
async function openCommit(show: c.Show): Promise<void> {
  for (const f of [...show.files].reverse()) {
    await openFile(show, f.path, notes, undefined, true);
  }
  setTimeout(() => vscode.window.visibleTextEditors.forEach(markRead), 300); // short files fit on one screen
}

// --- the reading gate --------------------------------------------------------------------------------

/** Files of a commit the engineer has scrolled to the end of. Kept per feature, so a reload does not reset it. */
function readFiles(sha: string): Set<string> {
  const feature = status?.feature;
  const saved = feature ? context.workspaceState.get<Record<string, string[]>>(`explain.read.${feature}`, {}) : {};
  return new Set(saved[sha] ?? []);
}

/** An editor showing a commit's new version (explain-git:/<path>?<sha>) whose last line is on screen counts as read. */
function markRead(editor: vscode.TextEditor): void {
  const uri = editor.document.uri;
  if (uri.scheme !== SCHEME || !status) {
    return;
  }
  const sha = uri.query;
  const file = uri.path.slice(1);
  const row = status.pending.find((r) => r.commit === sha);
  if (!row || !shown || shown.show.commit !== sha || !shown.show.files.some((f) => f.path === file)) {
    return; // the old side of a diff, or another commit
  }
  const last = Math.max(...editor.visibleRanges.map((r) => r.end.line), -1);
  if (last < editor.document.lineCount - 2) {
    return;
  }
  const done = readFiles(sha);
  if (done.has(file)) {
    return;
  }
  done.add(file);
  const key = `explain.read.${status.feature}`;
  const saved = context.workspaceState.get<Record<string, string[]>>(key, {});
  context.workspaceState.update(key, { ...saved, [sha]: [...done] }).then(() => postReview());
}

/** Approve: refused until every file was read, then the quiz runs in the chat; the verdict follows a pass. */
async function requestApproval(sha: string): Promise<void> {
  const show = shown?.show.commit === sha ? shown.show : await c.cli<c.Show>(["show", sha, "--feature", status!.feature]);
  const unread = show.files.filter((f) => !readFiles(sha).has(f.path));
  if (unread.length) {
    await openCommit(show);
    throw new Error(`Scroll to the end of ${unread.length} more file${unread.length === 1 ? "" : "s"} before approving: ` +
      unread.map((f) => f.path).join(", "));
  }
  const feature = await requireFeature();
  await startExplainer(feature);
  quizzing = { sha, since: show.quiz?.t ?? null };
  explainer.note(`Approval quiz · #${show.step} · ${sha.slice(0, 7)}`, sha);
  chatView.reveal();
  explainer.send(`Quiz me before I approve ${sha.slice(0, 7)} (step #${show.step}).`, {
    hidden: true,
    label: "Preparing your quiz…",
  });
}

/** While a quiz runs: a new pass records the approval; a new fail ends the quiz and leaves the commit up. */
async function checkQuiz(): Promise<boolean> {
  if (!quizzing || !status) {
    return false;
  }
  const { sha, since } = quizzing;
  if (!status.pending.some((r) => r.commit === sha && r.verdict === null)) {
    quizzing = undefined; // rejected, or approved some other way
    return false;
  }
  const show = await c.cli<c.Show>(["show", sha, "--feature", status.feature]);
  if (!show.quiz || show.quiz.t === since) {
    return false;
  }
  quizzing = undefined;
  if (show.quiz.result === "pass") {
    await verdict(sha, "approve");
    vscode.window.setStatusBarMessage(`Explain: quiz passed, ${sha.slice(0, 7)} approved`, 5000);
  } else {
    vscode.window.showWarningMessage(`Explain: quiz not passed for ${sha.slice(0, 7)}. ${show.quiz.summary}`);
  }
  return true;
}

async function postChat(): Promise<void> {
  const messages = await Promise.all(
    explainer.messages.map(async (m) => ({ ...m, html: m.role === "explainer" ? await render(m.text) : undefined })),
  );
  chatView.post({
    type: "chat",
    messages,
    busy: explainer.busy,
    activity: explainer.activity,
    running: explainer.running,
  });
}

/** Keep the explainer going without the engineer having to ask: explain new commits in the background, walk the
 * engineer through each commit as it comes up for review, and start the interview when everything is approved. */
function automate(feature: string): void {
  if (!status || !explainer.running || explainer.feature !== feature) {
    return;
  }
  if (wasDone === undefined) {
    wasDone = status.done;
  }
  if (status.done && wasDone === false) {
    interviewDue = true;
  }
  if (!status.done) {
    interviewDue = false;
  }
  wasDone = status.done;
  if (explainer.busy) {
    return;
  }
  const unexplained = status.pending.filter((row) => !row.explained).map((row) => row.commit);
  const key = unexplained.join(",");
  if (unexplained.length && key !== lastPoke) {
    lastPoke = key;
    explainer.send("New commits to explain.", { hidden: true, quiet: true, label: "Explaining new commits…" });
    return;
  }
  const next = status.pending.find((row) => row.verdict === null);
  const walked = context.workspaceState.get<string[]>(`explain.walked.${feature}`, []);
  if (next?.explained && walked.includes(next.commit) && !explainer.presented(next.commit)) {
    void presentCommit(next); // e.g. after a reload: show its explanation again, without asking the model
  }
  if (next?.explained && !walked.includes(next.commit)) {
    context.workspaceState.update(`explain.walked.${feature}`, [...walked, next.commit]);
    walkThrough(next).catch((err) => explainer.note(`Could not load ${next.commit.slice(0, 7)}: ${err.message}`));
    return;
  }
  if (interviewDue && !status.interview?.current) {
    interviewDue = false;
    explainer.note("Signoff interview");
    chatView.reveal();
    explainer.send("Ready to sign off.", { hidden: true, label: "Starting the signoff interview…" });
  }
}

/** The explanation the explainer wrote for a commit, without its Notes (those are pinned on the diff). */
async function explanationOf(sha: string): Promise<string | null> {
  const show = shown?.show.commit === sha ? shown.show : await c.cli<c.Show>(["show", sha, "--feature", status!.feature]);
  return show.explanation ? show.explanation.split(/^## Notes\s*$/m)[0].trim() : null;
}

/** Put a commit's explanation in the chat, as the explainer's message, under a divider naming the commit. */
async function presentCommit(row: c.Row, entry?: c.Entry): Promise<boolean> {
  if (lastPresented === row.commit) {
    return true;
  }
  const explanation = await explanationOf(row.commit);
  explainer.note(
    entry
      ? `The fix for ${entry.id} · #${row.step} · ${row.commit.slice(0, 7)}`
      : `#${row.step} · ${row.commit.slice(0, 7)} · ${row.subject}`,
    row.commit,
  );
  if (!explanation) {
    explainer.note("Not explained yet: the explainer is on it.");
    return false;
  }
  lastPresented = row.commit;
  explainer.say(explanation, row.commit);
  chatView.reveal();
  return true;
}

/** As a commit comes up for review: its explanation at once, then the explainer's guided follow-up. */
async function walkThrough(row: c.Row): Promise<void> {
  const position = status ? status.pending.findIndex((r) => r.commit === row.commit) + 1 : 0;
  const entry = row.resolves ? status?.open.find((e) => e.id === row.resolves) : undefined;
  if (!explainer.presented(row.commit)) {
    lastPresented = undefined;
    await presentCommit(row, entry); // once: a click or a reload may already have put it in the chat
  }
  const answers = entry
    ? ` It answers ${entry.id}, my ${entry.kind} of step #${entry.step} (${entry.sha}): "${entry.note}". ` +
      "Start with whether it does what I asked."
    : "";
  explainer.send(
    `I'm reviewing ${row.commit.slice(0, 7)} (step #${row.step}) now` +
      (position ? `, ${position} of ${status!.pending.length} awaiting review.` : ".") +
      " Its explanation is already in the chat above. Walk me through it." +
      answers,
    { hidden: true, label: entry ? `Checking the fix for ${entry.id}…` : `Walking you through #${row.step}…` },
  );
}

// --- agents ------------------------------------------------------------------------------------------

/** The chat's agent for this feature: grill-me until the plan is approved (seeded), the explainer after. */
async function startExplainer(feature: string): Promise<void> {
  explainer.start(feature, c.root(), (await c.seeded(feature)) ? "explainer" : "planner");
  chatView.reveal();
}

/** Gate 2: the engineer approved the draft plan. Seed scoping.md, then start the coder and the explainer. */
async function approvePlan(feature: string): Promise<void> {
  const result = await c.cli<{ plan_rev: string; spec: boolean }>(["seed", "--feature", feature]);
  vscode.window.setStatusBarMessage(`Explain: plan approved (${result.plan_rev.slice(7, 19)}); the coder is starting`, 5000);
  await launchCoder(feature);
  await startExplainer(feature); // the planner session ends; the explainer takes over the chat
}

/** The Start flow's "New feature": create the branches, then interview the engineer in the chat. */
async function startNew(name: string): Promise<void> {
  await c.cli(["start", name]);
  await forget(name);
  starting = false;
  await selectFeature(name);
}

async function launchCoder(feature: string): Promise<void> {
  vscode.window.terminals.find((t) => t.name === CODER)?.dispose();
  const { command: claude, coderModel } = agent();
  const term = vscode.window.createTerminal({
    name: CODER,
    cwd: path.join(await c.sharedDir(feature), "work"),
    location: vscode.TerminalLocation.Panel,
  });
  term.show(true);
  term.sendText(`${claude} --permission-mode acceptEdits${coderModel ? ` --model ${coderModel}` : ""} "/explain-code ${feature}"`);
}

/** Gives a started feature its plan: grill-me in the chat (the Start flow), or, from the command palette only,
 * seed from a plan.md file (then start both agents). The sidebar never offers arbitrary plan files. */
type PlanChoice = { kind: "file"; path: string } | { kind: "browse" } | { kind: "grill" };

/** The permission rule that would let the coder run this again without asking, e.g. Bash(python -m pytest:*). */
function allowRule(tool: string | null, command: string | null): string | null {
  if (!tool) {
    return null;
  }
  if (tool !== "Bash" || !command) {
    return tool;
  }
  // Only plain commands: a loop, a pipe or a chain would turn into a meaningless or far too broad rule.
  if (/[;&|`$<>(){}]/.test(command) || /^\s*(until|while|for|if|do|case|cd|export|source)\b/.test(command)) {
    return null;
  }
  const words = command.trim().split(/\s+/);
  const two = ["python", "python3", "npm", "npx", "uv", "pip", "pip3", "git", "cargo", "go", "make"].includes(words[0]);
  const prefix = words.slice(0, words[0].match(/^python3?$/) && words[1] === "-m" ? 3 : two ? 2 : 1).join(" ");
  return /[()]/.test(prefix) ? null : `Bash(${prefix}:*)`;
}

async function plan(feature: string, choice?: PlanChoice): Promise<void> {
  if (!choice) {
    const how = await vscode.window.showQuickPick(
      [
        { label: "Use an existing plan.md", detail: "Seeds scoping.md from a file, then starts the coder and the explainer" },
        { label: "Plan with grill-me", detail: "Opens a Claude Code terminal running /grill-me" },
      ],
      { placeHolder: `How should ${feature} be planned?` },
    );
    if (!how) {
      return;
    }
    choice = how.label === "Plan with grill-me" ? { kind: "grill" } : { kind: "browse" };
  }
  if (choice.kind === "grill") {
    await startExplainer(feature); // grill-me in the chat
    return;
  }
  let file = choice.kind === "file" ? choice.path : undefined;
  if (!file) {
    const picked = await vscode.window.showOpenDialog({ filters: { Markdown: ["md"] }, canSelectMany: false, openLabel: "Use this plan" });
    if (!picked) {
      return;
    }
    file = picked[0].fsPath;
  }
  await c.cli(["seed", "--feature", feature, "--plan", file]);
  const recent = context.globalState.get<string[]>("explain.recentPlans", []);
  await context.globalState.update("explain.recentPlans", [file, ...recent.filter((p) => p !== file)].slice(0, 5));
  await launchCoder(feature);
  await startExplainer(feature);
}

/** Start a feature from the sidebar's Start form. */
async function startFeature(name: string, choice: PlanChoice): Promise<void> {
  await c.cli(["start", name]);
  await forget(name);
  await selectFeature(name);
  await plan(name, choice);
}

/** A new feature may reuse an old name: drop what the panel remembered about the old one. */
async function forget(feature: string): Promise<void> {
  for (const key of ["session", "chat", "session.plan", "chat.plan", "walked", "read"]) {
    await context.workspaceState.update(`explain.${key}.${feature}`, undefined);
  }
}

async function discard(feature: string): Promise<void> {
  const pick = await vscode.window.showWarningMessage(
    `Discard feature ${feature}?`,
    { modal: true, detail: "This deletes its branches (B and A), the coder's work folder, and every explanation and verdict. Nothing pushed or attested elsewhere is touched." },
    "Discard",
  );
  if (pick !== "Discard") {
    return;
  }
  if (explainer.feature === feature) {
    explainer.reset();
  }
  vscode.window.terminals.find((t) => t.name === CODER)?.dispose();
  await c.cli(["discard", feature]);
  await forget(feature);
  await context.workspaceState.update("explain.feature", undefined);
  selected = undefined;
  shown = undefined;
  notes.clear();
  vscode.window.setStatusBarMessage(`Explain: discarded ${feature}`, 4000);
}

async function requireFeature(): Promise<string> {
  const feature = await c.currentFeature(context.workspaceState);
  if (!feature) {
    throw new Error("No feature selected. Start one, or pick one with Explain: Select Feature.");
  }
  return feature;
}

async function selectFeature(feature: string): Promise<void> {
  await context.workspaceState.update("explain.feature", feature);
  selected = undefined;
  shown = undefined;
  lastPoke = "";
  wasDone = undefined;
  interviewDue = false;
  await context.workspaceState.update(`explain.walked.${feature}`, []);
  notes.clear();
  await startExplainer(feature);
}

// --- what the views send back ---------------------------------------------------------------------

async function verdict(sha: string, action: string, note = ""): Promise<void> {
  const feature = await requireFeature();
  const result = await c.cli(["verdict", sha, action, "--feature", feature, ...(note ? ["--note", note] : [])]);
  selected = undefined;
  doomed = [];
  draft = undefined;
  openNext = true; // show the next commit's diff
  const entry = result.entry ? ` as ${result.entry}` : "";
  vscode.window.setStatusBarMessage(`Explain: ${action} ${sha.slice(0, 7)}${entry}`, 4000);
}

let tryTerminal: vscode.Terminal | undefined;

/** "Test this code": check out a commit (or B, the approved branch) in a separate scratch worktree and open a terminal
 * there, so the engineer can run the code or its tests without touching their checkout or the coder's. The scratch copy
 * is reset each time: edits made there are thrown away. */
async function tryCode(feature: string, sha: string | null): Promise<void> {
  const dir = path.join(await c.sharedDir(feature), "try");
  const ref = sha ?? `explain/${feature}`;
  await c.run("git", ["worktree", "prune"]);
  const listed = await c.run("git", ["worktree", "list", "--porcelain"]);
  const norm = (p: string) => path.resolve(p).toLowerCase();
  const exists = listed.split(/\r?\n/).some((line) => line.startsWith("worktree ") && norm(line.slice(9)) === norm(dir));
  if (exists) {
    await c.run("git", ["checkout", "--detach", "--force", ref], undefined, dir);
    await c.run("git", ["clean", "-fdq"], undefined, dir);
  } else {
    await c.run("git", ["worktree", "add", "--detach", "--force", dir, ref]);
  }
  tryTerminal?.dispose();
  const label = sha ? sha.slice(0, 7) : "approved branch";
  tryTerminal = vscode.window.createTerminal({ name: `Explain: test ${label}`, cwd: dir });
  tryTerminal.show();
  vscode.window.setStatusBarMessage(`Explain: terminal opened on ${label}, a separate copy; changes there are not kept`, 6000);
}

async function attest(): Promise<void> {
  const feature = await requireFeature();
  const result = await c.cli(["attest", "--feature", feature, "--interview", "passed"]);
  const link: string | null = result.pr ?? result.compare;
  const message = `Explain: attested ${result.commit.slice(0, 7)}. ${result.messages.join(" ")}`;
  if (link) {
    if ((await vscode.window.showInformationMessage(message, "Open")) === "Open") {
      await vscode.env.openExternal(vscode.Uri.parse(link));
    }
  } else {
    vscode.window.showInformationMessage(message);
  }
}

async function onMessage(message: any): Promise<void> {
  try {
    switch (message.type) {
      case "select": {
        selected = message.sha;
        openNext = true;
        await postReview();
        postCommits();
        const row = status?.history.find((r) => r.commit === message.sha);
        if (row) {
          await presentCommit(row); // clicking a commit brings its explanation into the chat
        }
        break;
      }
      case "verdict":
        if (message.action === "approve") {
          await requestApproval(message.sha); // the reading gate, then the quiz; never a direct approve
        } else {
          quizzing = undefined;
          await verdict(message.sha, message.action, message.note);
        }
        break;
      case "cancelQuiz":
        quizzing = undefined;
        break;
      case "openFile":
        if (shown) {
          await openFile(shown.show, message.path, notes);
        }
        break;
      case "tryCode":
        await tryCode(await requireFeature(), message.sha ?? null);
        return;
      case "openAll":
        if (shown) {
          await openAll(shown.show, notes);
        }
        break;
      case "attest":
        await attest();
        break;
      case "send": {
        const feature = await requireFeature();
        await startExplainer(feature); // no-op when the right agent is already running
        explainer.send(message.text);
        break;
      }
      case "walk": {
        const row = status?.history.find((r) => r.commit === message.sha);
        if (row && explainer.running) {
          await walkThrough(row);
        }
        break;
      }
      case "jumpTo": {
        // Review's "Show": scroll the chat back to this commit's explanation (posting it first if it is not there).
        const row = status?.history.find((r) => r.commit === message.sha);
        if (row && !explainer.presented(row.commit)) {
          lastPresented = undefined;
          await presentCommit(row);
          await postChat();
        }
        chatView.reveal();
        setTimeout(() => chatView.tell({ type: "jump", sha: message.sha, nonce: Date.now() }), 150);
        return;
      }
      case "preview":
        doomed = message.shas ?? [];
        postCommits();
        return;
      case "draft": {
        const sha = nextToReview();
        if (!sha) {
          throw new Error("Nothing is awaiting review, so there is nothing to patch.");
        }
        draft = { id: Date.now(), sha, action: message.action, text: message.text };
        selected = undefined;
        reviewView.reveal();
        break;
      }
      case "openLine":
        if (shown) {
          await openFile(shown.show, message.path, notes, message.line);
        }
        break;
      case "startForm":
        await startFeature(message.name, message.choice);
        break;
      case "startNew":
        await startNew(message.name);
        break;
      case "continueFeature":
        starting = false;
        await selectFeature(message.name);
        break;
      case "cancelStart":
        starting = false;
        break;
      case "setProfile": {
        const result = await c.cli<c.Profile>(["profile", "--set", message.id]);
        vscode.window.setStatusBarMessage(`Explain: grill-me will use the ${result.id} profile in this repository`, 4000);
        break;
      }
      case "approvePlan":
        await approvePlan(await requireFeature());
        break;
      case "showChat":
        chatView.reveal();
        return;
      case "finishInterview": {
        // The engineer has heard enough questions: grill-me stops and writes the plan, open points as risks.
        await startExplainer(await requireFeature());
        chatView.reveal();
        explainer.send("That's enough questions. Write the plan now: put anything still open in it as a risk or " +
          "an acceptance line, and list those under Open questions in the preamble.");
        break;
      }
      case "planForm":
        await plan(await requireFeature(), message.choice);
        break;
      case "allow": {
        await c.cli(["allow", message.rule, "--feature", await requireFeature()]);
        vscode.window.showInformationMessage(
          `Explain: the coder may now run ${message.rule} without asking. Answer the prompt that is open now in its terminal.`,
        );
        vscode.commands.executeCommand("explain.showCoder");
        break;
      }
      case "command":
        await vscode.commands.executeCommand(`explain.${message.name}`);
        return;
    }
  } catch (err) {
    vscode.window.showErrorMessage(`Explain: ${(err as Error).message}`);
  }
  await refresh();
}

// --- activation ----------------------------------------------------------------------------------------

export function activate(ctx: vscode.ExtensionContext): void {
  context = ctx;
  const coreReady = setup(ctx).catch((err) => vscode.window.showErrorMessage(`Explain: ${err.message}`));
  c.setReady(coreReady);
  const log = vscode.window.createOutputChannel("Explain");
  explainer = new Explainer(ctx.workspaceState, log);
  notes = new Notes(async (question) => {
    chatView.reveal();
    return explainer.send(question);
  });
  commitsView = new View(ctx.extensionUri, "commits", onMessage);
  reviewView = new View(ctx.extensionUri, "review", onMessage);
  chatView = new ChatPanel(ctx.extensionUri, onMessage);
  settingsView = new SettingsPanel(ctx.extensionUri, onSettings);
  commitsView.resolved = () => widenSidebarOnce();
  statusBar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 50);
  statusBar.command = "explain.commits.focus";

  const command = (name: string, fn: (...args: any[]) => Promise<unknown>) =>
    ctx.subscriptions.push(
      vscode.commands.registerCommand(`explain.${name}`, async (...args: any[]) => {
        try {
          await fn(...args);
        } catch (err) {
          vscode.window.showErrorMessage(`Explain: ${(err as Error).message}`);
        } finally {
          await refresh();
        }
      }),
    );

  command("gitInit", async () => {
    // One click for a folder that is not a repository yet: git init, a first commit, then Explain's own setup.
    const folder = c.root();
    const pick = await vscode.window.showWarningMessage(
      `Set up git and Explain in ${path.basename(folder)}?`,
      { modal: true, detail: "Runs git init here and commits the folder's current files as \"Initial commit\" " +
        "(anything your .gitignore excludes is left out). Then sets up Explain (.explain/config.json, the hook in " +
        ".claude/settings.json, the skills in .claude/skills/) and commits that too. Nothing is pushed." },
      "Set up and commit",
    );
    if (pick !== "Set up and commit") {
      return;
    }
    await c.run("git", ["init"], undefined, folder);
    await c.run("git", ["add", "-A"], undefined, folder);
    await c.run("git", ["commit", "--allow-empty", "-m", "Initial commit"], undefined, folder);
    await c.cli(["init", "--commit"]);
    await check();
    vscode.window.showInformationMessage("Explain: git and Explain are set up in this folder. Start a feature when ready.");
  });
  command("init", async () => {
    const branch = (await c.run("git", ["rev-parse", "--abbrev-ref", "HEAD"])).trim();
    const pick = await vscode.window.showWarningMessage(
      `Set up Explain in this repository and commit it to ${branch}?`,
      { modal: true, detail: "Writes .explain/config.json, adds Explain's hook and allow list to .claude/settings.json, " +
        "copies the three skills to .claude/skills/, and commits those files. Nothing is pushed. The coder's worktree " +
        "only gets committed setup, which is why the commit is needed before Start." },
      "Set up and commit",
    );
    if (pick !== "Set up and commit") {
      return;
    }
    const result = await c.cli(["init", "--commit"]);
    vscode.window.showInformationMessage(
      result.committed
        ? `Explain: set up this repository and committed it (${result.committed.slice(0, 7)}).`
        : "Explain: this repository is already set up.",
    );
  });

  command("start", async () => {
    starting = true; // the sidebar asks: new feature, or continue one
    await vscode.commands.executeCommand("explain.commits.focus");
  });

  command("plan", async () => plan(await requireFeature()));
  command("settings", async () => {
    settingsView.reveal();
    await postSettings();
  });
  command("discard", async () => discard(await requireFeature()));

  command("selectFeature", async () => {
    const pick = await vscode.window.showQuickPick(await c.features(), { placeHolder: "Feature to review" });
    if (pick) {
      await selectFeature(pick);
    }
  });

  command("launchCoder", async () => launchCoder(await requireFeature()));
  command("showCoder", async () => {
    const term = vscode.window.terminals.find((t) => t.name === CODER);
    if (term) {
      term.show(false);
    } else {
      await launchCoder(await requireFeature());
    }
  });
  command("showChat", async () => chatView.reveal());
  command("restartExplainer", async () => {
    explainer.reset();
    lastPoke = "";
    lastPresented = undefined;
    await context.workspaceState.update(`explain.walked.${await requireFeature()}`, []); // walk the current one again
    await startExplainer(await requireFeature());
  });
  command("refresh", async () => undefined);

  command("openPlan", async () => {
    const file = path.join(await c.sharedDir(await requireFeature()), "scoping.md");
    await vscode.window.showTextDocument(vscode.Uri.file(file), { preview: true, viewColumn: vscode.ViewColumn.One });
  });

  command("steer", async () => {
    const text = await vscode.window.showInputBox({ prompt: "Steer: a standing instruction for the coder", ignoreFocusOut: true });
    if (text?.trim()) {
      const result = await c.cli(["steer", text, "--feature", await requireFeature()]);
      vscode.window.setStatusBarMessage(`Explain: steer recorded as ${result.entry}`, 4000);
    }
  });

  command("attest", attest);
  command("replyNote", async (reply: vscode.CommentReply) => notes.reply(reply));

  ctx.subscriptions.push(
    log,
    statusBar,
    notes,
    { dispose: () => explainer.stop() },
    explainer.onDidChange(() => {
      postChat();
      postReview();
      if (!status && explainer.busy !== planningBusy) {
        planningBusy = explainer.busy;
        refresh(); // the planning view's spinner follows grill-me
      }
    }),
    vscode.window.onDidChangeTextEditorVisibleRanges((e) => markRead(e.textEditor)),
    vscode.window.onDidChangeVisibleTextEditors((editors) => editors.forEach(markRead)),
    vscode.window.registerWebviewViewProvider("explain.commits", commitsView),
    vscode.window.registerWebviewViewProvider("explain.review", reviewView),
    vscode.workspace.registerTextDocumentContentProvider(SCHEME, new GitFiles()),
  );

  let polling = false;
  const timer = setInterval(async () => {
    if (polling) {
      return;
    }
    polling = true;
    try {
      await refresh();
    } finally {
      polling = false;
    }
  }, POLL_MS);
  ctx.subscriptions.push({ dispose: () => clearInterval(timer) });

  boot();
}

/** The settings page: what the CLI reports, plus where the core runs from. */
async function postSettings(): Promise<void> {
  try {
    const [config, profile] = await Promise.all([c.cli<c.Config>(["config"]), c.cli<c.Profile>(["profile"])]);
    const core = bundled();
    settingsView.post({
      type: "settings",
      config,
      profile,
      core: core ? `bundled, run by ${core.python}` : vscode.workspace.getConfiguration("explain").get<string>("pythonPath")
        ? "explain.pythonPath" : "`explain` from PATH",
      version: context.extension.packageJSON.version,
      requirements: checked(),
      agent: {
        tool: vscode.workspace.getConfiguration("explain").get<string>("agent") || "claude-code",
        command: vscode.workspace.getConfiguration("explain").get<string>("claudePath") || "",
        coderModel: vscode.workspace.getConfiguration("explain").get<string>("coderModel") || "default",
        explainerModel: vscode.workspace.getConfiguration("explain").get<string>("explainerModel") || "default",
      },
    });
  } catch (err) {
    settingsView.post({ type: "error", message: (err as Error).message });
  }
}

async function onSettings(message: any): Promise<void> {
  try {
    switch (message.type) {
      case "save": {
        await c.cli(["config", "--set", `integration_branch=${message.integration_branch ?? ""}`,
          "--set", `max_unverified=${message.max_unverified}`]);
        if (message.profile && message.profile !== message.currentProfile) {
          await c.cli(["profile", "--set", message.profile]);
        }
        const cfg = vscode.workspace.getConfiguration("explain");
        const target = vscode.ConfigurationTarget.Global;
        await cfg.update("agent", message.agent || "claude-code", target);
        await cfg.update("coderModel", message.coderModel || "default", target);
        await cfg.update("explainerModel", message.explainerModel || "default", target);
        await cfg.update("claudePath", message.command || "", target);
        await check();
        vscode.window.setStatusBarMessage("Explain: settings saved", 3000);
        break;
      }
      case "command":
        await vscode.commands.executeCommand(`explain.${message.name}`);
        break;
      case "recheck":
        await check();
        break;
      case "openConfig":
        await vscode.window.showTextDocument(vscode.Uri.file(path.join(c.root(), ".explain", "config.json")));
        return;
    }
  } catch (err) {
    vscode.window.showErrorMessage(`Explain: ${(err as Error).message}`);
  }
  await postSettings();
  await refresh();
}

/** Requirements that failed the last check, for the sidebar's banner. */
/** Whether the open folder is inside a git repository that has at least one commit. */
async function isRepo(): Promise<boolean> {
  if (!vscode.workspace.workspaceFolders?.length) {
    return false;
  }
  try {
    await c.run("git", ["rev-parse", "--verify", "HEAD"]);
    return true;
  } catch {
    return false;
  }
}

function missing(): { name: string; fix: string }[] {
  return checked().filter((r) => !r.ok).map((r) => ({ name: r.name, fix: r.fix }));
}

async function boot(): Promise<void> {
  // Open the Explain sidebar every time the extension starts; the engineer can close it.
  vscode.commands.executeCommand("workbench.view.extension.explain").then(undefined, () => undefined);
  // Every start: check what Explain needs, and say what is missing.
  const failed = (await check()).filter((r) => !r.ok);
  if (failed.length) {
    vscode.window.showWarningMessage(`Explain: missing ${failed.map((r) => r.name).join(", ")}. ${failed[0].fix}`,
      "Open Settings").then((pick) => pick && vscode.commands.executeCommand("explain.settings"));
    await refresh();
    if (failed.some((r) => r.name === "Python 3.10+")) {
      return; // nothing below can run without the core
    }
  }
  try {
    const version = await c.contract();
    if (version !== c.CONTRACT) {
      vscode.window.showErrorMessage(`Explain: the core speaks contract ${version}; this extension needs ${c.CONTRACT}.`);
      return;
    }
  } catch {
    vscode.window.showErrorMessage(
      "Explain: cannot run the core. Install Python 3.10+ (python, python3 or py on PATH), or set explain.pythonPath.",
    );
    return;
  }
  if (!(await isRepo())) {
    await refresh(); // shows the "not a git repository" screen with its Set up button
    return;
  }
  void offerSkillUpdate(); // a toast; boot does not wait for the answer
  const feature = await c.currentFeature(context.workspaceState);
  if (feature) {
    await startExplainer(feature);
  }
  await refresh();
  await postChat();
}

/** When this repository's copies of Explain's skills are older than the ones this extension carries, offer to update
 * them. Updating commits them (explain init --commit), because the coder's worktree only gets committed setup. */
async function offerSkillUpdate(): Promise<void> {
  const repo = c.root();
  const bundledSkills = path.join(context.extensionPath, "skills");
  if (!fs.existsSync(path.join(repo, ".explain", "config.json")) || !fs.existsSync(bundledSkills)) {
    return;
  }
  const read = (file: string) => {
    try {
      return fs.readFileSync(file, "utf8").replace(/\r\n/g, "\n");
    } catch {
      return null;
    }
  };
  const stale = ["grill-me", "explain-code", "explain-review"].filter((name) =>
    read(path.join(repo, ".claude", "skills", name, "SKILL.md")) !== read(path.join(bundledSkills, name, "SKILL.md")));
  if (!stale.length) {
    return;
  }
  const pick = await vscode.window.showInformationMessage(
    `Explain: this repository has older copies of ${stale.join(", ")}. Update them to this extension's version?`,
    { detail: "Copies the new skills into .claude/skills/ and commits them. Nothing is pushed." },
    "Update and commit",
  );
  if (pick === "Update and commit") {
    try {
      await c.cli(["init", "--commit"]);
      vscode.window.setStatusBarMessage("Explain: skills updated", 4000);
    } catch (err) {
      vscode.window.showErrorMessage(`Explain: ${(err as Error).message}`);
    }
  }
}

/** The Explain sidebar starts narrow; widen it once per workspace so Review has room. Engineers can drag it back. */
function widenSidebarOnce(): void {
  if (context.workspaceState.get("explain.widened")) {
    return;
  }
  context.workspaceState.update("explain.widened", true);
  setTimeout(async () => {
    await vscode.commands.executeCommand("explain.commits.focus");
    for (let i = 0; i < 2; i++) {
      await vscode.commands.executeCommand("workbench.action.increaseViewWidth");
    }
  }, 500);
}

export function deactivate(): void {
  explainer?.stop();
}
