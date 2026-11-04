// Explain VS Code extension (MVP1, contract 3). Layout: the Explain sidebar on the left (Commits graph, Review,
// Explainer chat), diffs in the middle, the coder's Claude Code terminal on the right. The extension runs the
// `explain` CLI for everything it shows or records; the explainer is a background Claude Code session.
import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";
import * as c from "./cli";
import { Notes, GitFiles, openAll, openFile, SCHEME } from "./diff";
import { Explainer } from "./explainer";
import { ChatPanel, View } from "./views";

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

let commitsView: View;
let reviewView: View;
let chatView: ChatPanel;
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
  const feature = await c.currentFeature(context.workspaceState);
  if (!feature) {
    status = undefined;
    commitsView.post({ type: "empty", plans: await findPlans() });
    commitsView.badge(0, "");
    reviewView.post({ type: "empty" });
    statusBar.hide();
    return;
  }
  if (!(await c.seeded(feature))) {
    status = undefined;
    commitsView.post({ type: "unplanned", feature, plans: await findPlans() });
    reviewView.post({ type: "empty" });
    statusBar.hide();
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
  const key = `${sha}:${row.explained}:${row.verdict}`;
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
  });
  if (openNext) {
    openNext = false;
    await openCommit(shown.show);
  }
}

/** The commit's diff in the middle: one file directly, several in VS Code's multi-file diff. */
async function openCommit(show: c.Show): Promise<void> {
  if (show.files.length === 1) {
    await openFile(show, show.files[0].path, notes);
  } else if (show.files.length > 1) {
    await openAll(show, notes);
  }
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
  lastPresented = undefined; // always show it when it comes up, even if it was clicked before
  await presentCommit(row, entry);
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

async function startExplainer(feature: string): Promise<void> {
  if (await c.seeded(feature)) {
    explainer.start(feature, c.root());
    chatView.reveal();
  }
}

async function launchCoder(feature: string): Promise<void> {
  vscode.window.terminals.find((t) => t.name === CODER)?.dispose();
  const claude = vscode.workspace.getConfiguration("explain").get<string>("claudePath") || "claude";
  const term = vscode.window.createTerminal({
    name: CODER,
    cwd: path.join(await c.sharedDir(feature), "work"),
    location: vscode.TerminalLocation.Panel,
  });
  term.show(true);
  term.sendText(`${claude} --permission-mode acceptEdits "/explain-code ${feature}"`);
}

/** Gives a started feature its plan: seed from a plan.md (then start both agents), or plan it with grill-me. */
type PlanChoice = { kind: "file"; path: string } | { kind: "browse" } | { kind: "grill" };

/** plan.md files the Start form offers: ones in the workspace, and ones used before. */
async function findPlans(): Promise<{ path: string; label: string; title: string }[]> {
  const found = await vscode.workspace.findFiles("**/*plan*.md", "**/{node_modules,.git}/**", 30);
  const recent = context.globalState.get<string[]>("explain.recentPlans", []).filter((p) => fs.existsSync(p));
  const paths = [...new Set([...recent, ...found.map((u) => u.fsPath)])];
  return paths.map((p) => {
    let title = "";
    try {
      title = /^# Plan: (.+)$/m.exec(fs.readFileSync(p, "utf8"))?.[1]?.trim() ?? "";
    } catch {
      // unreadable: list it without a title
    }
    return { path: p, label: vscode.workspace.asRelativePath(p), title };
  }).filter((p) => p.title); // only real Explain plans
}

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
    const claude = vscode.workspace.getConfiguration("explain").get<string>("claudePath") || "claude";
    const term = vscode.window.createTerminal({
      name: "Explain: grill-me",
      cwd: c.root(),
      location: { viewColumn: vscode.ViewColumn.Two },
    });
    term.sendText(`${claude} "/grill-me ${feature}"`);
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
  for (const key of ["session", "chat", "walked"]) {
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
        await verdict(message.sha, message.action, message.note);
        break;
      case "openFile":
        if (shown) {
          await openFile(shown.show, message.path, notes);
        }
        break;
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
        if (!explainer.running) {
          await startExplainer(feature);
        }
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
  const log = vscode.window.createOutputChannel("Explain");
  explainer = new Explainer(ctx.workspaceState, log);
  notes = new Notes(async (question) => {
    chatView.reveal();
    return explainer.send(question);
  });
  commitsView = new View(ctx.extensionUri, "commits", onMessage);
  reviewView = new View(ctx.extensionUri, "review", onMessage);
  chatView = new ChatPanel(ctx.extensionUri, onMessage);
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

  command("init", async () => {
    const result = await c.cli(["init", "--commit"]);
    vscode.window.showInformationMessage(
      result.committed
        ? `Explain: set up this repository and committed it (${result.committed.slice(0, 7)}).`
        : "Explain: this repository is already set up.",
    );
  });

  command("start", async () => {
    const name = await vscode.window.showInputBox({
      prompt: "Feature name (lower case, e.g. tags)",
      validateInput: (v) => (/^[a-z0-9][a-z0-9._-]*$/.test(v) ? null : "Lower-case letters, digits, '.', '_', '-'"),
    });
    if (!name) {
      return;
    }
    await c.cli(["start", name]);
    await forget(name);
    await selectFeature(name);
    await plan(name);
  });

  command("plan", async () => plan(await requireFeature()));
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
    }),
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

async function boot(): Promise<void> {
  try {
    const version = await c.contract();
    if (version !== c.CONTRACT) {
      vscode.window.showErrorMessage(`Explain: the core speaks contract ${version}; this extension needs ${c.CONTRACT}.`);
      return;
    }
  } catch {
    vscode.window.showErrorMessage(
      "Explain: cannot run `explain`. Install the core (pip install -e <explain repo>) or set explain.pythonPath.",
    );
    return;
  }
  const feature = await c.currentFeature(context.workspaceState);
  if (feature) {
    await startExplainer(feature);
  }
  await refresh();
  await postChat();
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
