// Explain VS Code extension (MVP1, contract 3). Layout: the Explain sidebar on the left (Commits graph, Review),
// diffs in the middle, the Explainer chat as the right editor column, the coder's Claude Code terminal in the bottom
// panel. The extension runs the `explain` CLI for everything it shows or records; the explainer is a background
// Claude Code session.
import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";
import * as c from "./cli";
import { fileAt, Notes, GitFiles, openCompare, openFile, SCHEME } from "./diff";
import { aboutEngineer, agent, bundled, check, checked, PROFILES, setup, you } from "./core";
// Not the same "agent": core's agent() reads Claude Code's command and models from settings; the ./agent module
// is the Explainer class, the running Claude Code session behind the chat and the background writer.
import { chatKey, Explainer, Message } from "./agent";
import { hideQuizAnswers } from "./events";
import { parseWhere, pickStatements, QuizBox, shuffleChoices, TrueFalse, trueFalseBlocks } from "./quizbox";
import { Highlights } from "./selection";
import { ChatPanel, filesColumn, SettingsPanel, View } from "./views";

const POLL_MS = 3000;
const CODER = "Explain: coder";

let context: vscode.ExtensionContext;
let status: c.Status | undefined;
let selected: string | undefined; // the commit the Review view shows; undefined = the next to review
let shown: { key: string; show: c.Show; html: string; brief: string } | undefined;
let lastPoke = "";
const WRITER_TRIES = 3;
const writerTries = new Map<string, number>(); // unexplained commits (joined) -> times the writer was asked
let writerStarts = 0; // times pokeWriter (re)started the writer since the last success
let writerStarting = false;
let writerMark = 0; // writer.messages.length at the last poke: where to look for its failure
let outLog: { appendLine(text: string): void } | undefined; // the Explain output channel
let testingSha: string | undefined; // the commit whose touched-file tests are running now
const testsStarted = new Set<string>(); // commits whose touched-file tests this window already ran
let writerProblem = ""; // why the writer could not explain, shown in the Review summary in place of the spinner
let lastWake = ""; // the state wakeCoder last looked at
let interviewDue = false; // every commit was just approved; start the interview once the explainer is free
let openNext = false;
let lastPresented: string | undefined; // the commit whose explanation the chat showed last
let doomed: string[] = []; // commits a reject being typed would drop, highlighted in the graph
let draft: { id: number; sha: string; action: "patch" | "reject"; text: string; reason?: string } | undefined; // from the chat
let coderSeen = ""; // the coder.json timestamp already announced
let wasDone: boolean | undefined; // undefined until the first status, so a reload does not restart the interview
let starting = false; // the sidebar shows the Start flow (new or continue), even while a feature is selected
let quizzing: { sha: string; since: string | null } | undefined; // Approve was pressed: the quiz runs in the chat

/** Sets (or clears) the running quiz, kept in workspaceState so a reload in the middle of it still records the pass. */
function setQuizzing(value: typeof quizzing): void {
  if (value?.sha !== quizzing?.sha || !value) {
    quizBox?.reset(); // a new quiz, or none: no box left at the code
    batch = undefined; // and no round left half asked
  }
  quizzing = value;
  if (status?.feature) {
    context.workspaceState.update(`explain.quiz.${status.feature}`, value);
    saveBatch();
  }
}

function loadQuizzing(feature: string): void {
  quizzing = context.workspaceState.get<typeof quizzing>(`explain.quiz.${feature}`);
}

let commitsView: View;
let reviewView: { post(state: object): void; reveal(): void };
let chatView: ChatPanel;
let settingsView: SettingsPanel;
let planningBusy = false; // the last busy state the planning view was drawn with
let explainer: Explainer;
let writer: Explainer; // explains new commits in the background (see Role in agent.ts)
let general: Explainer; // the chat with no feature (General chats in the chat list)
let quizzer: Explainer; // prepares each commit's approval quiz in the background, on its own model (explain.quizModel)
/** Quiz rounds prepared ahead of time, by commit: shown the moment the engineer presses Approve. */
const prepared = new Map<string, string>();
let preparing: string | undefined; // the commit the quizzer is writing a round for
let preparedFor: { sha: string; step: number | null } | undefined; // the quiz now asked came from `prepared`
const usedRounds = new Set<string>(); // quizzer messages already stored, so one round is never filed twice
let notes: Notes;
let quizBox: QuizBox | undefined;
/** A round the explainer wrote in one message (every question with its answer): the extension asks the questions one
 * at a time, records each answer with `explain quiz --answer` itself, and sends the explainer all the results at the
 * end, so answering takes no model turn. */
const doneBatches = new Set<string>();
type Batch = { sha: string; key: string; questions: TrueFalse[]; index: number; answers: string[]; results: boolean[]; lines: string[]; right: number };
let batch: Batch | undefined;

/** The round in progress and the finished ones, kept in workspaceState: after a reload the round resumes at the same
 * question with the same picked statements, instead of being asked (and recorded) again from the start. */
function saveBatch(): void {
  if (status?.feature) {
    context.workspaceState.update(`explain.quizBatch.${status.feature}`, batch);
    context.workspaceState.update(`explain.quizDone.${status.feature}`, [...doneBatches].slice(-20));
  }
}

function savedBatch(feature: string, key: string): Batch | undefined {
  const saved = context.workspaceState.get<Batch>(`explain.quizBatch.${feature}`);
  return saved?.key === key ? saved : undefined;
}

function roundDone(feature: string, key: string): boolean {
  return doneBatches.has(key) || context.workspaceState.get<string[]>(`explain.quizDone.${feature}`, []).includes(key);
}

// The last lines of Explain's log and its errors, for "Report a problem".
const recent: string[] = [];
function remember(text: string): void {
  recent.push(...text.split(/\r?\n/).filter(Boolean).map((l) => l.slice(0, 300)));
  recent.splice(0, Math.max(0, recent.length - 80));
}

function showError(err: unknown): void {
  const message = (err as Error)?.message ?? String(err);
  remember(`error: ${message}`);
  vscode.window.showErrorMessage(`Explain: ${message}`);
}

/** A problem report the tester reads, completes and sends: versions, requirements, the feature's state, recent log. */
async function reportProblem(): Promise<void> {
  const core = await c.coreVersion().then((v) => `${v.version} (contract ${v.contract})`, () => "not running");
  const reqs = checked().map((r) => `${r.ok ? "ok" : "MISSING"} ${r.name}: ${r.detail}`).join("\n- ");
  const feature = status ? `${status.feature}: ${status.history.length} approved, ${status.pending.length} awaiting review, ` +
    `${status.open.length} open entries` : "none selected";
  const text = `## Explain problem report\n\n**What happened:** \n\n**What you expected:** \n\n**Steps to get there:** \n\n---\n` +
    `- Extension ${context.extension.packageJSON.version} (contract ${c.CONTRACT}), core ${core}\n` +
    `- VS Code ${vscode.version}, ${process.platform} ${process.arch}\n- ${reqs}\n- Feature: ${feature}\n\n` +
    "Recent log (check it holds nothing private before sending):\n\n```\n" + recent.join("\n") + "\n```\n";
  await vscode.window.showTextDocument(await vscode.workspace.openTextDocument({ language: "markdown", content: text }));
  await vscode.env.clipboard.writeText(text);
  const pick = await vscode.window.showInformationMessage(
    "Explain: the report is open and copied. Fill in what happened, then send it to the Explain team.", "Open issues page");
  if (pick) {
    await vscode.env.openExternal(vscode.Uri.parse(`${context.extension.packageJSON.repository.url}/issues/new`));
  }
}

const rendered = new Map<string, string>(); // markdown -> html: the chat is re-posted on every change
async function render(markdown: string): Promise<string> {
  const hit = rendered.get(markdown);
  if (hit !== undefined) {
    return hit;
  }
  let html: string;
  try {
    html = await vscode.commands.executeCommand<string>("markdown.api.render", markdown);
  } catch {
    html = `<pre>${markdown.replace(/[&<>]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[ch]!)}</pre>`;
  }
  if (rendered.size > 400) {
    rendered.clear();
  }
  rendered.set(markdown, html);
  return html;
}

function nextToReview(): string | undefined {
  return status?.pending.find((row) => row.verdict === null)?.commit;
}

// --- state → views --------------------------------------------------------------------------------

async function refresh(): Promise<void> {
  if (!(await isRepo())) {
    // Not a git repository (or no folder open): say so plainly, not a raw git error.
    status = undefined;
    commitsView.post({ type: "noRepo", folder: vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? null });
    commitsView.badge(0, "");
    reviewView.post({ type: "empty" });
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
    commitsView.post({ type: "start", features, profile, config, current: feature ?? null, missing: missing(),
      requirements: checked() });
    commitsView.badge(0, "");
    reviewView.post({ type: "empty" });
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
    return;
  }
  try {
    status = await c.cli<c.Status>(["status", "--feature", feature]);
  } catch (err) {
    commitsView.post({ type: "error", message: (err as Error).message });
    return;
  }
  if (quizzing === undefined) {
    loadQuizzing(feature);
    if (quizTarget()) {
      void askAtTheCode(); // a reload in the middle of a round: ask its current question again, at the code and in the chat
    }
  }
  if (selected && !status.history.some((row) => row.commit === selected)) {
    selected = undefined; // rejected away
  }
  postCommits();
  const waiting = status.pending.filter((row) => row.verdict === null).length;
  commitsView.badge(
    waiting + (status.coder ? 1 : 0),
    status.coder ? "The coder is asking permission" : `${waiting} commit${waiting === 1 ? "" : "s"} to review`,
  );
  announceCoder(status.coder);
  try {
    if (await checkQuiz()) {
      status = await c.cli<c.Status>(["status", "--feature", feature]); // the approval moved B
      postCommits();
    }
  } catch (err) {
    showError(err);
  }
  await postReview();
  automate(feature);
  void wakeCoder(feature);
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

type Event = { kind: "approve" | "patch" | "fix" | "reject" | "pending" | "steer" | "interview"; text: string; sha?: string };

/** Every verdict in order, for the Review view's Timeline: commits as they were reviewed, each reject where its
 * redo came, standing steers, and the interview. */
function timeline(s: c.Status): Event[] {
  const entries = [...s.open, ...s.resolved];
  const events: Event[] = [];
  const quiz = (r: c.Row) => (r.quiz ? `, pre-flight check ${r.quiz === "pass" ? "passed" : "not passed"}` : "");
  for (const row of s.history) {
    const answered = row.resolves ? entries.find((e) => e.id === row.resolves) ?? s.rejected.find((e) => e.id === row.resolves) : undefined;
    if (answered?.kind === "reject") {
      const rej = s.rejected.find((e) => e.id === answered.id);
      const dropped = rej?.dropped?.length ? `; dropped ${rej.dropped.map((d) => `#${d.step}`).join(", ")}` : "";
      events.push({ kind: "reject", text: `#${answered.step} rejected (${answered.reason ?? "no reason"}): ${answered.note}${dropped}` });
    }
    const patch = entries.find((e) => e.kind === "patch" && e.sha && row.commit.startsWith(e.sha));
    const label = `#${row.step} ${row.subject}`;
    if (row.verdict === "patch" && patch) {
      events.push({ kind: "patch", sha: row.commit,
        text: `${label}: patched ${patch.id} "${patch.note}"${patch.resolved_by ? `, fixed by ${patch.resolved_by}` : ", fix pending"}` });
    } else if (row.verdict === "approve" || row.on_b) {
      events.push({ kind: row.resolves ? "fix" : "approve", sha: row.commit,
        text: `${label}: approved${row.resolves ? ` (answers ${row.resolves})` : ""}${quiz(row)}` });
    } else {
      events.push({ kind: "pending", sha: row.commit, text: `${label}: awaiting review` });
    }
  }
  for (const rej of s.rejected.filter((e) => !e.resolved_by && !s.history.some((r) => r.resolves === e.id))) {
    events.push({ kind: "reject", text: `#${rej.step} rejected (${rej.reason ?? "no reason"}): ${rej.note}; redo pending` });
  }
  for (const steer of entries.filter((e) => e.kind === "steer")) {
    events.push({ kind: "steer", text: `Steer ${steer.id}: ${steer.note}` });
  }
  if (s.interview) {
    events.push({ kind: "interview", text: `Signoff interview: ${s.interview.assessment}${s.interview.attested ? `, attested in ${s.interview.attested.slice(0, 7)}` : s.interview.current ? "" : " (out of date)"}` });
  }
  return events;
}

/** First-try misses for the signoff card, fetched once per position of B. */
let misses: { key: string; value: c.QuizMisses | undefined } | undefined;
async function quizMisses(): Promise<c.QuizMisses | undefined> {
  const key = `${status!.feature}:${status!.refs.b}`;
  if (misses?.key !== key) {
    let value: c.QuizMisses | undefined;
    try {
      value = await c.cli<c.QuizMisses>(["quiz-misses", "--feature", status!.feature]);
    } catch {
      value = undefined; // an older core: the card shows no miss list
    }
    misses = { key, value };
  }
  return misses.value;
}

async function postReview(): Promise<void> {
  if (!status) {
    return;
  }
  const events = timeline(status);
  const sha = selected ?? nextToReview();
  const row = status.history.find((r) => r.commit === sha);
  if (!sha || !row) {
    reviewView.post({
      timeline: events,
      type: status.done ? "signoff" : "idle",
      progress: status.progress,
      coder: status.coder,
      interview: status.interview,
      misses: status.done ? await quizMisses() : undefined,
      steps: Object.fromEntries(status.history.map((r) => [r.commit, { step: r.step, subject: r.subject }])),
      busy: explainer.busy,
      running: explainer.running,
    });
    return;
  }
  const key = `${sha}:${row.explained}:${row.verdict}:${row.quiz}:${you().summaryStyle}`;
  if (shown?.key !== key) {
    const show = await c.cli<c.Show>(["show", sha, "--feature", status.feature]);
    const html = show.explanation ? await render(show.explanation) : "";
    const lead = show.explanation ? briefOf(show.explanation, you().summaryStyle) : "";
    shown = { key, show, html, brief: lead ? await render(lead) : "" };
  }
  if (!shown.show.tests_run && row.verdict === null) {
    testTouched(status.feature, sha); // the engineer is looking at it: test what it touched before they approve
  }
  const waiting = status.pending.filter((r) => r.verdict === null);
  const later = status.pending.slice(status.pending.findIndex((r) => r.commit === sha) + 1);
  reviewView.post({
    timeline: events,
    drops: later.map((r) => ({ commit: r.commit, step: r.step })),
    draft: draft?.sha === sha ? draft : undefined,
    entry: row.resolves ? status.open.find((e) => e.id === row.resolves) : undefined,
    type: "commit",
    show: shown.show,
    html: shown.html,
    brief: shown.brief,
    row,
    isNext: sha === nextToReview(),
    position: waiting.findIndex((r) => r.commit === sha) + 1,
    total: waiting.length,
    read: [...readFiles(sha)],
    quizzing: quizzing?.sha === sha,
    quizRounds: quizzing?.sha === sha ? await liveRounds(sha) : undefined,
    quizQuestions: shown.show.quiz_questions,
    writer: row.explained ? undefined : { problem: writerProblem, busy: writer.busy, running: writer.running },
    testing: testingSha === sha,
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
  context.workspaceState.update(key, { ...saved, [sha]: [...done] }).then(() => {
    postReview();
    postChat();
  });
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
  setQuizzing({ sha, since: show.quiz?.t ?? null });
  explainer.note(`Pre-flight check · #${show.step} · ${sha.slice(0, 7)}`, sha);
  showFeatureChat();
  const ready = prepared.get(sha);
  if (ready) {
    // Written ahead by the quizzer: shown now, asked by the extension; the explainer joins for the results.
    prepared.delete(sha);
    preparedFor = { sha, step: show.step };
    explainer.say(ready, sha);
    return;
  }
  preparedFor = undefined;
  explainer.send(`Run the pre-flight check before I approve ${sha.slice(0, 7)} (step #${show.step}).`, {
    hidden: true,
    label: "Preparing your pre-flight check…",
  });
}

/** When the quizzer finishes a turn, files the round it wrote under the commit it was preparing. */
async function collectPreparedQuiz(): Promise<void> {
  if (!preparing || quizzer.busy) {
    return;
  }
  const last = [...quizzer.messages].reverse().find((m) => m.role === "explainer");
  if (!last || usedRounds.has(last.text)) {
    return;
  }
  const questions = trueFalseBlocks(last.text);
  if (questions.length > 0 && questions.every((q) => (q.whenTrue && q.whenFalse) || q.answer === "true" || q.answer === "false")) {
    usedRounds.add(last.text);
    prepared.set(preparing, last.text);
  }
  preparing = undefined; // a round or not, it is done: without one, Approve asks the explainer as before
}

/** grill-me writes the spec and the plan as ```spec / ```plan blocks in the chat, and the extension saves them with
 * `explain spec` / `explain plan save`: no shell heredoc, which Claude Code's allow rules do not match reliably, and
 * any agent can write a block. A plan the core refuses goes back to the planner with the error, to fix. */
const savedBlocks = new Set<string>();
async function savePlanningBlocks(): Promise<void> {
  if (explainer.role !== "planner" || explainer.busy) {
    return;
  }
  const last = [...explainer.messages].reverse().find((m) => m.role === "explainer");
  const feature = explainer.feature;
  if (!last || !feature) {
    return;
  }
  for (const match of last.text.matchAll(/```(spec|plan)[^\n]*\n([\s\S]*?)\n```/g)) {
    const [, kind, text] = match;
    const key = `${feature}:${kind}:${text}`;
    if (savedBlocks.has(key)) {
      continue;
    }
    savedBlocks.add(key);
    try {
      await c.cli(kind === "spec" ? ["spec", "--feature", feature] : ["plan", "save", "--feature", feature], text + "\n");
      vscode.window.setStatusBarMessage(`Explain: ${kind === "spec" ? "your summary" : "the plan"} is saved`, 4000);
      refresh();
    } catch (err) {
      explainer.send(`The ${kind} was not saved: ${(err as Error).message}\nFix it and write the whole \`\`\`${kind} block again.`,
        { hidden: true, label: `Fixing the ${kind}…` });
    }
  }
}

/** The quiz's rounds as recorded so far (the explainer records each answer), for the review view's dots. */
async function liveRounds(sha: string): Promise<c.QuizRound[]> {
  try {
    return (await c.cli<c.Show>(["show", sha, "--feature", status!.feature])).quiz_rounds ?? [];
  } catch {
    return [];
  }
}

/** A round's target while the signoff interview runs: no commit is under review then, so its answers are not
 * recorded with `explain quiz`, and its questions are asked in the chat only. */
const SIGNOFF = "signoff";

/** What a quiz round would be about now: the commit being approved, the signoff interview once every commit is
 * approved and it has no current record, or nothing. */
function quizTarget(): string | undefined {
  if (quizzing) {
    return quizzing.sha;
  }
  return status?.done && !status.interview?.current ? SIGNOFF : undefined;
}

/** While a quiz runs, the explainer's newest ```truefalse question also opens at its lines, in a box there. */
async function askAtTheCode(): Promise<void> {
  const sha = quizTarget();
  if (!sha || !quizBox || explainer.busy) {
    return;
  }
  const last = [...explainer.messages].reverse().find((m) => m.role === "explainer");
  const questions = last ? trueFalseBlocks(last.text) : [];
  if (!questions.length) {
    return;
  }
  try {
    const show = sha === SIGNOFF ? undefined
      : shown?.show.commit === sha ? shown.show : await c.cli<c.Show>(["show", sha, "--feature", status!.feature]);
    const withAnswers = questions.filter((q) => q.choice || q.answer === "true" || q.answer === "false" || (q.whenTrue && q.whenFalse));
    if (withAnswers.length === questions.length) {
      // A whole round in one message (even of one question): asked here, one question at a time.
      const key = `${sha}:${last!.text.length}:${questions[0].statement}`;
      if (batch?.key !== key && !roundDone(status!.feature, key)) {
        const resumed = savedBatch(status!.feature, key); // a reload in the middle of this round
        if (resumed) {
          batch = resumed;
        } else {
          pickStatements(questions); // true or false by chance, not by the model's habit
          shuffleChoices(questions); // and a multiple-choice retest's right letter too
          batch = { sha, key, questions, index: 0, answers: [], results: [], lines: [], right: 0 };
          saveBatch();
        }
        postChat();
        if (show) {
          await quizBox.ask(show, batch.questions[batch.index], batch.index + 1, batch.questions.length, batch.results);
        }
      }
      return;
    }
    if (!show) {
      return; // the signoff interview's open questions are answered in the chat
    }
    const rounds = await liveRounds(sha);
    const round = rounds[rounds.length - 1];
    const size = show.quiz_questions ?? 0;
    // A full round already recorded means this question opens the next one; a retest's length is not known ahead.
    const fresh = !round || round.questions.length >= size;
    const number = fresh ? 1 : round.questions.length + 1;
    const total = !fresh && round.kind === "retest-missed" ? 0 : size;
    await quizBox.ask(show, questions[questions.length - 1], number, total);
  } catch (err) {
    console.error(`Explain quiz box: ${(err as Error).message}`); // the chat card still asks the question
  }
}

/** True while the extension is asking a round itself (the round's questions are in the explainer's last message). */
function roundRunning(): boolean {
  return !!batch && batch.sha === quizTarget();
}

/** The quiz question open right now, for "Explain this" (which must not answer it), or undefined. */
function openQuizQuestion(): string | undefined {
  if (roundRunning()) {
    return `True or false: ${batch!.questions[batch!.index].statement}`;
  }
  if (!quizzing) {
    return undefined;
  }
  // A retest of the misses (multiple choice), asked by the explainer in the chat: its last message holds it.
  const last = [...explainer.messages].reverse().find((m) => m.role === "explainer");
  return last ? last.text.slice(-1500) : "A pre-flight check question is open in the chat.";
}

/** An answer as the quiz card and the box send it: True or False first, or "I don't know." */
function isQuizAnswer(text: string): boolean {
  const first = text.split("\n")[0].trim();
  return /^(true|false)$/i.test(first) || /^I don't know\.?$/i.test(first);
}

/** While a round runs, anything else sent to the explainer would be recorded as an answer, or end the round's cards
 * in the chat. It is held: the text goes back into the chat's box, to send once the round is answered. */
function holdDuringRound(text?: string): void {
  if (text) {
    chatView.tell({ type: "held", text });
  }
  vscode.window.showInformationMessage("A pre-flight check is running. Answer the question (True, False or I don't know) " +
    "first; your message is kept in the chat box. Or cancel the check in the Review panel.");
}

/** An answer from the chat card or the box. During a batched round it is recorded here and the next question asked;
 * after the last one the explainer gets every result in one message. Otherwise it goes to the explainer as before. */
async function answerOrSend(text: string): Promise<void> {
  if (!batch || batch.sha !== quizTarget()) {
    batch = undefined;
    explainer.send(text);
    return;
  }
  const signoff = batch.sha === SIGNOFF;
  const q = batch.questions[batch.index];
  const first = text.split("\n")[0].trim();
  const letter = /^([A-F])\)?\s*$/i.exec(first)?.[1] ?? /^([A-F])\)/.exec(first)?.[1];
  const given = q.choice ? (letter?.toLowerCase() ?? "dont-know")
    : /^true\b/i.test(first) ? "true" : /^false\b/i.test(first) ? "false" : "dont-know";
  const confidence = /^Confidence:\s*(.+)$/im.exec(text)?.[1].trim().toLowerCase();
  const why = /^Why:\s*(.+)$/im.exec(text)?.[1].trim() ?? "";
  const correct = given === q.answer;
  try {
    if (!signoff) await c.cli(["quiz", batch.sha, "--feature", status!.feature, "--answer", given, "--round", String(q.round),
      "--kind", q.kind, "--scope", q.scope || "commit", "--statement", q.statement, "--correct", String(correct),
      "--where", q.where, "--explanation", q.explanation, ...(confidence ? ["--confidence", confidence] : []),
      ...(why ? ["--why", why] : [])]);
  } catch (err) {
    console.error(`Explain quiz: could not record the answer: ${(err as Error).message}`);
  }
  const shownAnswer = given === "dont-know" ? "I don't know"
    : q.choice ? given.toUpperCase() : given === "true" ? "True" : "False";
  batch.answers.push(`${shownAnswer}${confidence ? ` (${confidence})` : ""}`);
  batch.right += correct ? 1 : 0;
  batch.results.push(correct);
  batch.lines.push(`Q${batch.index + 1} [${q.scope}] ${q.where}: "${q.statement}": answered ${shownAnswer}` +
    `${confidence ? ` (${confidence})` : ""}, ${correct ? "right" : "wrong"}${why ? `. Why: ${why}` : ""}`);
  batch.index += 1;
  saveBatch();
  if (batch.index < batch.questions.length) {
    postChat();
    if (!signoff) {
      const sha = batch.sha;
      const show = shown?.show.commit === sha ? shown.show : await c.cli<c.Show>(["show", sha, "--feature", status!.feature]);
      await quizBox?.ask(show, batch.questions[batch.index], batch.index + 1, batch.questions.length, batch.results);
    }
    return;
  }
  const done = batch;
  doneBatches.add(done.key); // the explainer's message still holds the round until it replies: do not ask it again
  batch = undefined;
  saveBatch();
  quizBox?.clear();
  const recorded = signoff ? "the signoff interview's, not recorded with explain quiz"
    : "already recorded with explain quiz; do not record them again";
  const ahead = preparedFor?.sha === done.sha
    ? `Pre-flight check for ${done.sha.slice(0, 7)} (step #${preparedFor.step}). The round was prepared in advance and has ` +
      "been asked; carry on from step 4 of the Pre-flight check.\n"
    : "";
  preparedFor = undefined;
  explainer.send(`${ahead}My answers, ${done.right} of ${done.questions.length} right (${recorded}):\n${done.lines.join("\n")}`,
    { label: "Scoring your answers…" });
}

/** While a quiz runs: a new pass records the approval; a new fail ends the quiz and leaves the commit up. */
async function checkQuiz(): Promise<boolean> {
  if (!quizzing || !status) {
    return false;
  }
  const { sha, since } = quizzing;
  if (!status.pending.some((r) => r.commit === sha && r.verdict === null)) {
    setQuizzing(undefined); // rejected, or approved some other way
    return false;
  }
  const show = await c.cli<c.Show>(["show", sha, "--feature", status.feature]);
  if (!show.quiz || show.quiz.t === since) {
    return false;
  }
  setQuizzing(undefined);
  if (show.quiz.result === "pass") {
    await verdict(sha, "approve");
    vscode.window.setStatusBarMessage(`Explain: pre-flight check passed, ${sha.slice(0, 7)} approved`, 5000);
  } else {
    vscode.window.showWarningMessage(`Explain: pre-flight check not passed for ${sha.slice(0, 7)}. ${show.quiz.summary}`);
  }
  return true;
}

// --- The chat list: General chats (no feature) and each feature's chats -------------------------------------

/** What the chat panel shows: the current feature's live chat, a General chat, or a stored chat (read-only). */
type Viewing = { kind: "live" } | { kind: "general"; id: string } | { kind: "stored"; feature: string; chat: "plan" | "explainer" | "history" };
let viewing: Viewing = { kind: "live" };
type GeneralChat = { id: string; title: string; updated: number };

const GENERAL_PROMPT = "You are OwnIt's explainer in a general chat: no feature is running and no coder is working. " +
  "Answer the engineer's questions about this repository by reading the code (Read, Grep, Glob, git log/show/diff). " +
  "Keep answers short and concrete, with file:line references. You never edit files or start work yourself.\n\n" +
  "When the engineer describes something they want built or changed (a feature, a fix, a refactor), first help them " +
  "think it through in a reply or two, then end that reply with exactly one fenced block so the chat can offer to " +
  "start it:\n```start-feature\nName: short_snake_case_name\nGoal: one sentence on what it will do\n```\n" +
  "Offer it once per idea; if they say not now, keep chatting and do not offer it again for the same idea. " +
  "Starting it hands this conversation to grill-me, which plans the feature with them.";

function generalChats(): GeneralChat[] {
  return context.workspaceState.get<GeneralChat[]>("explain.generalChats", []);
}

async function saveGeneralChat(id: string, patch: Partial<GeneralChat>): Promise<void> {
  const list = generalChats();
  const at = list.findIndex((g) => g.id === id);
  const next = { ...(at >= 0 ? list[at] : { id, title: "New chat", updated: Date.now() }), ...patch };
  await context.workspaceState.update("explain.generalChats", at >= 0 ? list.map((g, i) => (i === at ? next : g)) : [next, ...list]);
}

/** Shows the current feature's chat (the agents' flows call this: a walkthrough or quiz needs the live chat). */
function showFeatureChat(): void {
  if (viewing.kind !== "live") {
    viewing = { kind: "live" };
    void postChat();
  }
  chatView.reveal();
}

function storedMessages(feature: string, chat: "plan" | "explainer" | "history"): Message[] {
  if (chat === "history") {
    return context.workspaceState.get<Message[]>(`explain.history.${feature}`, []);
  }
  return context.workspaceState.get<Message[]>(chatKey("chat", feature, chat === "plan" ? "planner" : "explainer"), []);
}

/** Tags each message for the chat's filters: which commit it is about, and whether it belongs to a quiz. */
function tagMessages(messages: Message[]): (Message & { about?: string; quiz?: boolean })[] {
  let about: string | undefined;
  let inQuiz = false;
  return messages.map((m) => {
    if (m.commit) about = m.commit;
    if (m.role === "explainer" && !m.quiet) inQuiz = /```(truefalse|choice)\b/.test(m.text) || /^\s*A\)\s/m.test(m.text);
    return { ...m, about, quiz: inQuiz && (m.role === "explainer" || m.role === "you") };
  });
}

let navCache: { at: number; value: object } | undefined;

/** The chat list for the panel's left rail (cached for 2 s: the chat is re-posted on every streamed event). */
async function chatNav(): Promise<object> {
  if (navCache && Date.now() - navCache.at < 2000) return navCache.value;
  navCache = { at: Date.now(), value: await buildNav() };
  return navCache.value;
}

async function buildNav(): Promise<object> {
  const current = await c.currentFeature(context.workspaceState).catch(() => undefined);
  const names = await c.features().catch(() => [] as string[]);
  const features = await Promise.all(names.map(async (name) => {
    const seeded = await c.seeded(name).catch(() => false);
    const count = (chat: "plan" | "explainer" | "history") =>
      storedMessages(name, chat).filter((m) => m.role === "you" || (m.role === "explainer" && !m.quiet)).length;
    const isCurrent = name === current;
    const toReview = isCurrent && status?.feature === name ? status.pending.filter((r) => r.verdict === null).length : 0;
    const state = !seeded ? "planning" : isCurrent && status?.done ? "done" : toReview ? "review" : "coding";
    return {
      name, current: isCurrent, state, toReview,
      chats: [
        { chat: "plan", title: "Planning · grill-me", count: count("plan") },
        ...(seeded ? [{ chat: "explainer", title: "Explainer", count: count("explainer") }] : []),
        ...(count("history") ? [{ chat: "history", title: "Earlier sessions", count: count("history") }] : []),
      ].filter((c2) => c2.count || (isCurrent && (c2.chat === "explainer" || (c2.chat === "plan" && !seeded)))),
    };
  }));
  features.sort((a, b) => Number(b.current) - Number(a.current));
  return { general: generalChats().sort((a, b) => b.updated - a.updated), features, current };
}

/** What the chat shows for a message: grill-me's ```spec and ```plan blocks hold markdown that the panel saves; shown
 * as fenced code they would read as raw text, so they are drawn as a quoted card with their markdown rendered. */
function forDisplay(text: string): string {
  // The plan is read in the sidebar's Plan view, not in the chat: here it is one card with a link to it.
  const steps = (body: string) => (body.match(/^##\s+#\d+/gm) || []).length;
  return text
    .replace(/```plan[^\n]*\n([\s\S]*?)(?:\n```|$)/g, (_all, body: string) => "```plan-saved\nSteps: " + steps(body) + "\n```")
    .replace(/```spec[^\n]*\n([\s\S]*?)(?:\n```|$)/g, (_all, body: string) =>
      "> **Your summary · saved as the spec**\n>\n" + body.split("\n").map((l) => `> ${l}`).join("\n"));
}

async function renderAll(messages: Message[]): Promise<object[]> {
  return Promise.all(tagMessages(messages).map(async (m) => ({ ...m, html: m.role === "explainer" ? await render(forDisplay(m.text)) : undefined })));
}

async function postChat(): Promise<void> {
  const nav = await chatNav();
  if (viewing.kind === "general") {
    const id = viewing.id;
    const live = general.feature === id;
    const msgs = live ? general.messages : context.workspaceState.get<Message[]>(chatKey("chat", id, "general"), []);
    chatView.post({
      type: "chat", nav, viewing, title: generalChats().find((g) => g.id === id)?.title ?? "New chat",
      messages: await renderAll(msgs),
      busy: live && general.busy, activity: live ? general.activity : "", since: general.since,
      running: true, // a General chat starts on the first message
      draft: live && general.draft ? await render(general.draft) : "",
    });
    return;
  }
  if (viewing.kind === "stored") {
    const { feature, chat } = viewing;
    chatView.post({
      type: "chat", nav, viewing, readOnly: true,
      title: `${feature} · ${chat === "plan" ? "Planning" : chat === "history" ? "Earlier sessions" : "Explainer"}`,
      messages: await renderAll(storedMessages(feature, chat)),
      busy: false, running: false, draft: "",
    });
    return;
  }
  const messages = await renderAll(explainer.messages);
  chatView.post({
    type: "chat",
    nav,
    viewing,
    title: explainer.feature ? `${explainer.feature} · ${explainer.role === "planner" ? "Planning" : "Explainer"}` : "Explainer",
    liveChat: explainer.role === "planner" ? "plan" : "explainer",
    filters: explainer.role === "explainer", // All · Questions · Quiz · per commit
    steps: status ? Object.fromEntries(status.history.map((r) => [r.commit, r.step])) : {},
    messages,
    busy: explainer.busy,
    activity: explainer.activity,
    since: explainer.since, // the turn's start, for the elapsed time next to the activity
    // A batched quiz round: which question is up and what was answered so far (the chat shows one card at a time).
    quizBatch: batch ? { index: batch.index, answers: batch.answers, results: batch.results,
      statements: batch.questions.map((q) => q.choice ? q.choice.question : q.statement),
      options: batch.questions.map((q) => q.choice?.options ?? null) } : undefined,
    running: explainer.running,
    draft: explainer.draft ? await render(forDisplay(hideQuizAnswers(explainer.draft))) : "", // no quiz answers while streaming
    // the read gate, for the chat's "Check your understanding" cards
    reading: shown ? { read: readFiles(shown.show.commit).size, total: shown.show.files.length } : undefined,
    history: explainer.history().length, // archived earlier sessions the engineer can bring back
  });
}

/** The chat list's clicks: open a chat, start a General one, delete one, or continue a feature's. */
async function onChatList(message: any): Promise<void> {
  navCache = undefined;
  switch (message.type) {
    case "newChat": {
      const id = `g${Date.now()}`;
      await saveGeneralChat(id, { title: "New chat", updated: Date.now() });
      viewing = { kind: "general", id };
      general.start(id, c.root(), "general", [aboutEngineer(), GENERAL_PROMPT].filter(Boolean).join("\n\n"));
      if (message.reveal) chatView.reveal();
      break;
    }
    case "openChat": {
      const target = message.target as Viewing;
      if (target.kind === "general") {
        viewing = target;
      } else if (target.kind === "stored") {
        const current = await c.currentFeature(context.workspaceState);
        const liveChat = target.feature === current && target.chat !== "history" &&
          (target.chat === "plan") === (explainer.role === "planner");
        viewing = liveChat ? { kind: "live" } : target;
        if (liveChat) await startExplainer(target.feature);
      } else {
        viewing = { kind: "live" };
      }
      break;
    }
    case "switchFeature": {
      viewing = { kind: "live" };
      await selectFeature(message.feature);
      break;
    }
    case "openGeneral": {
      const latest = generalChats().sort((a, b) => b.updated - a.updated)[0];
      if (!latest) return onChatList({ type: "newChat", reveal: true });
      viewing = { kind: "general", id: latest.id };
      chatView.reveal();
      break;
    }
    case "startFromChat": {
      // The General chat offered a feature and the engineer said yes: start it, and give grill-me the conversation.
      const name = String(message.name);
      const from = viewing.kind === "general" ? general.messages : [];
      const talk = from.filter((m) => m.role === "you" || (m.role === "explainer" && !m.quiet))
        .slice(-12).map((m) => `${m.role === "you" ? "Me" : "Explainer"}: ${m.text.replace(/```start-feature[\s\S]*?```/g, "").trim()}`)
        .join("\n\n").slice(-6000);
      await c.cli(["start", name]);
      await forget(name);
      starting = false;
      viewing = { kind: "live" };
      await selectFeature(name);
      void explainer.send(`Context before you start: I came from a general chat about this. The goal: ${message.goal || name}.\n\n` +
        `What we said there (most recent last):\n\n${talk}\n\nUse it: do not ask me again what this already answers.`,
        { hidden: true, label: "Reading the chat…" });
      break;
    }
    case "deleteChat": {
      const id = String(message.id);
      if (general.feature === id) general.reset();
      await context.workspaceState.update(chatKey("chat", id, "general"), undefined);
      await context.workspaceState.update(chatKey("session", id, "general"), undefined);
      await context.workspaceState.update("explain.generalChats", generalChats().filter((g) => g.id !== id));
      if (viewing.kind === "general" && viewing.id === id) viewing = { kind: "live" };
      break;
    }
    case "sendGeneral": {
      if (viewing.kind !== "general") return;
      const id = viewing.id;
      general.start(id, c.root(), "general", [aboutEngineer(), GENERAL_PROMPT].filter(Boolean).join("\n\n")); // no-op if running
      const chat = generalChats().find((g) => g.id === id);
      const title = chat && chat.title !== "New chat" ? chat.title : message.text.replace(/\s+/g, " ").slice(0, 48);
      await saveGeneralChat(id, { title, updated: Date.now() });
      void general.send(message.text);
      break;
    }
  }
  await postChat();
}

/** The reply as it is being written: only the live bubble is redrawn. */
async function postDraft(): Promise<void> {
  if (viewing.kind !== "live") return;
  chatView.tell({ type: "draft", html: explainer.draft ? await render(forDisplay(hideQuizAnswers(explainer.draft))) : "" });
}

/** Keep the explainer going without the engineer having to ask: explain new commits in the background, walk the
 * engineer through each commit as it comes up for review, and start the interview when everything is approved. */
/** The coder ended its turn (e.g. after `explain next` said "waiting") and nothing restarts a stopped Claude Code
 * session on its own. When `explain next` now has work for it (a fix or a step), type `/explain-code <f>` into its
 * terminal, once per state. Waiting for review costs nothing this way: an idle coder uses no tokens. */
async function wakeCoder(feature: string): Promise<void> {
  const term = vscode.window.terminals.find((t) => t.name.startsWith(CODER));
  if (!status?.coder_idle || status.coder || !term) {
    return;
  }
  const key = `${status.refs.a}:${status.refs.b}:${status.open.map((e) => e.id).join(",")}`;
  if (key === lastWake) {
    return; // asked already: `explain next` only changes its answer when one of these does
  }
  lastWake = key;
  const next = await c.cli<{ action: string }>(["next", "--wait", "0", "--feature", feature]).catch(() => null);
  if (next?.action !== "fix" && next?.action !== "go") {
    return;
  }
  term.sendText(`/explain-code ${feature}`, false);
  // Enter on its own (typed with the text, Claude Code may take it as part of a paste), and again until the hook
  // reports the prompt was submitted (UserPromptSubmit removes coder-idle).
  const idle = path.join(await c.sharedDir(feature), "coder-idle");
  for (const wait of [400, 3000, 6000]) {
    await new Promise((resolve) => setTimeout(resolve, wait));
    if (!fs.existsSync(idle)) {
      return;
    }
    term.sendText("\r", false);
  }
}

/** Keeps the background writer explaining new commits: starts it again if it exited, asks it again (up to
 * WRITER_TRIES times) when a turn ends with commits still unexplained, and records why it failed for the Review panel. */
function pokeWriter(feature: string): void {
  const unexplained = status?.pending.filter((row) => !row.explained).map((row) => row.commit) ?? [];
  if (!unexplained.length) {
    writerProblem = "";
    writerTries.clear();
    writerStarts = 0;
    return;
  }
  if (!writer.running || writer.feature !== feature) {
    // Not started yet, or it exited (a crash, a window reload): its first turn explains whatever is pending.
    if (writerStarts >= WRITER_TRIES) {
      writerProblem ||= lastWriterError() || "the background explainer keeps stopping";
    } else if (!writerStarting) {
      writerStarting = true;
      void c.seeded(feature).then((seeded) => {
        if (seeded && (!writer.running || writer.feature !== feature)) {
          writerStarts++;
          writer.start(feature, c.root(), "writer", aboutEngineer());
        }
      }).catch(() => undefined).finally(() => { writerStarting = false; });
    }
    return;
  }
  const key = unexplained.join(",");
  if (writer.busy || key === lastPoke) {
    return;
  }
  const tries = writerTries.get(key) ?? 0;
  if (tries >= WRITER_TRIES) {
    writerProblem ||= lastWriterError() || "the explainer ended its turn without saving the explanation";
    return;
  }
  writerTries.set(key, tries + 1);
  lastPoke = key;
  writerMark = writer.messages.length;
  outLog?.appendLine(`writer: explaining ${unexplained.map((s) => s.slice(0, 7)).join(", ")} (try ${tries + 1})`);
  void writer.send("New commits to explain.", { hidden: true, quiet: true, label: "Explaining new commits…" })
    .then(() => { lastPoke = ""; }); // the next status check asks again if any are still unexplained
}

/** The last error or failed tool call in the writer's log since the last poke, for the Review panel. */
function lastWriterError(): string {
  const bad = writer.messages.slice(writerMark).reverse().find((m) => m.role === "error" ||
    (m.role === "tool" && /^(blocked|failed)/.test(m.text)) || (m.role === "info" && /stopped \(exit/.test(m.text)));
  return bad ? bad.text.slice(0, 300) : "";
}

/** The review's tests: once the engineer opens a commit, `explain test --touched` runs the test files for the
 * files it touched (the explainer only reads the commit, so its explanation comes fast). One run at a time; the
 * Review chip shows the result when it lands. */
function testTouched(feature: string, sha: string): void {
  if (testingSha || testsStarted.has(sha)) {
    return;
  }
  testsStarted.add(sha);
  testingSha = sha;
  outLog?.appendLine(`tests: running the tests for the files ${sha.slice(0, 7)} touched`);
  void c.cli(["test", sha, "--touched", "--feature", feature])
    .catch((err) => outLog?.appendLine(`tests: ${sha.slice(0, 7)}: ${err.message}`))
    .finally(() => {
      testingSha = undefined;
      if (shown?.show.commit === sha) {
        shown = undefined; // re-read it: tests_run changed
      }
      void postReview();
    });
}

/** Review's "Try again": forget the failures and ask the writer again. */
function explainAgain(): void {
  writerProblem = "";
  writerTries.clear();
  writerStarts = 0;
  lastPoke = "";
  if (status) {
    pokeWriter(status.feature);
  }
  void postReview();
}

function automate(feature: string): void {
  pokeWriter(feature); // the writer does not need the chat's explainer: it runs even while grill-me or a General chat is open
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
  // While the engineer reads an explained commit, the quizzer writes its quiz round, so Approve shows it at once.
  const toPrepare = status.pending.find((row) => row.explained && row.verdict === null && !row.quiz &&
    !prepared.has(row.commit) && row.commit !== preparing && row.commit !== quizzing?.sha);
  if (toPrepare && quizzer.running && !quizzer.busy && !preparing) {
    preparing = toPrepare.commit;
    quizzer.send(`Prepare the pre-flight check for ${toPrepare.commit.slice(0, 7)} (step #${toPrepare.step}).`,
      { hidden: true, quiet: true, label: "Preparing the pre-flight check…" });
  }
  if (explainer.busy || quizzing) {
    return; // a quiz is a conversation: nothing else goes into the chat until it ends
  }
  const next = status.pending.find((row) => row.verdict === null);
  const walked = context.workspaceState.get<string[]>(`explain.walked.${feature}`, []);
  if (next?.explained && walked.includes(next.commit) && !explainer.presented(next.commit)) {
    void presentCommit(next); // e.g. after a reload: show its explanation again, without asking the model
  }
  if (next?.explained && !walked.includes(next.commit) && !you().walkthrough) {
    context.workspaceState.update(`explain.walked.${feature}`, [...walked, next.commit]);
    void presentCommit(next); // walkthrough off: the explanation still comes up, without the guided follow-up
    return;
  }
  if (next?.explained && !walked.includes(next.commit)) {
    context.workspaceState.update(`explain.walked.${feature}`, [...walked, next.commit]);
    walkThrough(next).catch((err) => explainer.note(`Could not load ${next.commit.slice(0, 7)}: ${err.message}`));
    return;
  }
  if (interviewDue && !status.interview?.current) {
    interviewDue = false;
    explainer.note("Signoff interview");
    showFeatureChat();
    explainer.send("Ready to sign off.", { hidden: true, label: "Starting the signoff interview…" });
  }
}

/** The explanation the explainer wrote for a commit, without its Notes (those are pinned on the diff). */
async function explanationOf(sha: string): Promise<string | null> {
  const show = shown?.show.commit === sha ? shown.show : await c.cli<c.Show>(["show", sha, "--feature", status!.feature]);
  return show.explanation ? show.explanation.split(/^## Notes\s*$/m)[0].trim() : null;
}

/** Put a commit's explanation in the chat, as the explainer's message, under a divider naming the commit. */
async function presentCommit(row: c.Row, entry?: c.Entry, force = false): Promise<boolean> {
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
  if (!force && !you().fullInChat) {
    // The engineer reads the short summary in the Review panel; the full text comes to the chat on request.
    explainer.note("Summary and impact are in the Review panel. Ask here, or press \"full explanation\" there.", row.commit);
    return true;
  }
  explainer.say(explanation, row.commit);
  showFeatureChat();
  return true;
}

/** The explanation's opening paragraph (what changed, before and after): the Review panel's short summary,
 *  as one bullet per sentence unless the user prefers a paragraph. */
function briefOf(explanation: string, style: "bullets" | "paragraph" = "bullets"): string {
  const blocks = explanation.split(/\n\s*\n/).map((b) => b.trim()).filter((b) => b && !b.startsWith("#") && !b.startsWith("```"));
  const lead = blocks[0] ?? "";
  if (style === "paragraph" || /^\s*([-*]|\d+\.)\s/m.test(lead)) return lead; // already a list: keep it
  const sentences = lead.replace(/\s*\n\s*/g, " ").split(/(?<=[.!?])\s+(?=[A-Z`*(\[])/).map((t) => t.trim()).filter(Boolean);
  return sentences.length > 1 ? sentences.map((t) => `- ${t}`).join("\n") : lead;
}

/** As a commit comes up for review: its explanation at once, then the explainer's guided follow-up. */
async function walkThrough(row: c.Row): Promise<void> {
  const position = status ? status.pending.findIndex((r) => r.commit === row.commit) + 1 : 0;
  const entry = row.resolves ? status?.open.find((e) => e.id === row.resolves) : undefined;
  if (!explainer.presented(row.commit)) {
    lastPresented = undefined;
    await presentCommit(row, entry); // once: a click or a reload may already have put it in the chat
  }
  const why = entry?.reason ? ` (reason: ${entry.reason})` : "";
  const answers = entry
    ? ` It answers ${entry.id}, my ${entry.kind} of step #${entry.step} (${entry.sha})${why}: "${entry.note}". ` +
      "Start with whether it does what I asked." +
      (entry.kind === "reject"
        ? ` Then say what changed since the rejected version (git diff ${entry.sha} ${row.commit.slice(0, 7)}).`
        : "")
    : "";
  // The writer session wrote the explanation, so this session has not seen it: hand it over with the request.
  const explanation = await explanationOf(row.commit);
  explainer.send(
    `I'm reviewing ${row.commit.slice(0, 7)} (step #${row.step}) now` +
      (position ? `, ${position} of ${status!.pending.length} awaiting review.` : ".") +
      " Its explanation is already in the chat above. Walk me through it." +
      answers +
      (explanation ? `\n\nThe explanation, as stored:\n\n${explanation}` : ""),
    { hidden: true, label: entry ? `Checking the fix for ${entry.id}…` : `Walking you through #${row.step}…` },
  );
}

// --- agents ------------------------------------------------------------------------------------------

/** The chat's agent for this feature: grill-me until the plan is approved (seeded), the explainer after. */
async function startExplainer(feature: string): Promise<void> {
  const seeded = await c.seeded(feature);
  explainer.start(feature, c.root(), seeded ? "explainer" : "planner", aboutEngineer());
  if (seeded) {
    writer.start(feature, c.root(), "writer", aboutEngineer());
    quizzer.start(feature, c.root(), "quizzer", aboutEngineer());
  }
  showFeatureChat();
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
  // bypassPermissions: the coder works in .git/explain/<f>/work, and Claude Code asks before every change under .git
  // whatever the mode, so acceptEdits still prompted for each edit. The PreToolUse hook (explain hook) still runs and
  // keeps it off the engineer's commands; every change it makes is reviewed as a commit anyway.
  term.sendText(`${claude} --permission-mode bypassPermissions${coderModel ? ` --model ${coderModel}` : ""} "/explain-code ${feature}"`);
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

/** A new feature may reuse an old name: drop what the panel remembered about the old one. */
async function forget(feature: string): Promise<void> {
  for (const key of ["session", "chat", "session.plan", "chat.plan", "walked", "read", "quiz", "quizBatch", "quizDone"]) {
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
  if (writer.feature === feature) {
    writer.reset();
    quizzer.reset();
    prepared.clear();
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
  writerTries.clear();
  writerProblem = "";
  writerStarts = 0;
  wasDone = undefined;
  interviewDue = false;
  await context.workspaceState.update(`explain.walked.${feature}`, []);
  loadQuizzing(feature);
  notes.clear();
  await startExplainer(feature);
}

// --- what the views send back ---------------------------------------------------------------------

async function verdict(sha: string, action: string, note = "", reason = ""): Promise<void> {
  const feature = await requireFeature();
  const result = await c.cli(["verdict", sha, action, "--feature", feature, ...(note ? ["--note", note] : []),
    ...(reason ? ["--reason", reason] : [])]);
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
  const args = ["attest", "--feature", feature, "--interview", "passed"];
  const session = explainer.feature === feature && explainer.role === "explainer" ? explainer.session : undefined;
  if (session) {
    args.push("--conversation", session); // the interview's transcript: its digest goes into the attestation
  }
  let result;
  try {
    result = await c.cli(args);
  } catch (err) {
    if (!/no-transcript-ok/.test((err as Error).message)) {
      throw err;
    }
    const pick = await vscode.window.showWarningMessage(
      "The interview transcript wasn't found, so the attestation can't include its digest.",
      { modal: true, detail: "Attest anyway? git-signoff records this as VERIFIED_BY_HUMAN_NO_TRANSCRIPT_DIGEST." },
      "Attest without it",
    );
    if (pick !== "Attest without it") {
      return;
    }
    result = await c.cli([...args, "--no-transcript-ok"]);
  }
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
  if (message.type === "stop") {
    // The chat's Stop button: ends the reply the agent on screen is writing.
    (viewing.kind === "general" ? general : explainer).interrupt();
    return;
  }
  if (message.type === "send" && viewing.kind === "live" && !explainer.feature &&
      !(await c.currentFeature(context.workspaceState).catch(() => undefined))) {
    await onChatList({ type: "newChat" }); // no feature yet: the message starts a General chat
  }
  if (["newChat", "openChat", "switchFeature", "deleteChat", "sendGeneral", "openGeneral", "startFromChat"].includes(message.type) ||
      (message.type === "send" && viewing.kind === "general")) {
    try {
      await onChatList(message.type === "send" ? { ...message, type: "sendGeneral" } : message);
    } catch (err) {
      showError(err);
    }
    return;
  }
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
          setQuizzing(undefined);
          await verdict(message.sha, message.action, message.note, message.reason);
        }
        break;
      case "history":
        explainer.showHistory(); // the chat's "Show earlier conversations" link
        break;
      case "cancelQuiz":
        setQuizzing(undefined);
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
          await openCommit(shown.show); // each file in its own tab, so each counts toward the reading gate
        }
        break;
      case "compareRejected":
        if (shown?.show.replaces) {
          const old = shown.show.replaces.commit;
          const files = (await c.run("git", ["show", "--name-only", "--format=", old])).split(/\r?\n/).filter(Boolean);
          await openCompare(shown.show, old, files, notes);
        }
        return;
      case "helpReject": {
        const row = status?.history.find((r) => r.commit === message.sha);
        await startExplainer(await requireFeature());
        showFeatureChat();
        explainer.send(
          `I'm thinking of rejecting ${message.sha.slice(0, 7)} (step #${row?.step}). Help me say why: from our ` +
            "conversation and the commit, pick a reason type (misread-plan, approach, bug, scope, quality or other) " +
            "and draft the note as a ```reject block whose first line is \"Reason: <type>\".",
          { label: "Drafting a reject note…" },
        );
        return;
      }
      case "ask": {
        if (roundRunning()) {
          holdDuringRound();
          return;
        }
        const feature = await requireFeature();
        await startExplainer(feature);
        showFeatureChat();
        const sha = nextToReview() ?? shown?.show.commit;
        if (message.kind === "where") {
          explainer.send("Where are we? Sum up the feature so far.");
        } else if (message.kind === "run" && sha) {
          explainer.send(`Show me how ${sha.slice(0, 7)} runs: trace one realistic call through the changed code, step by step.`);
        }
        return;
      }
      case "attest":
        await attest();
        break;
      case "send": {
        if (message.text === "Ready to sign off." && batch?.sha === SIGNOFF) {
          doneBatches.add(batch.key); // Restart interview: drop the round in progress, and do not ask it again
          batch = undefined;
          saveBatch();
        } else if (roundRunning() && !isQuizAnswer(message.text)) {
          holdDuringRound(message.text);
          break;
        }
        const feature = await requireFeature();
        await startExplainer(feature); // no-op when the right agent is already running
        await answerOrSend(message.text);
        break;
      }
      case "walk": {
        const row = status?.history.find((r) => r.commit === message.sha);
        if (row && explainer.running) {
          await walkThrough(row);
        }
        break;
      }
      case "askCommit": {
        // Review's "Ask about this commit": the question goes to the explainer, tied to the commit, answered in the chat.
        if (roundRunning()) {
          holdDuringRound(message.text);
          return;
        }
        await startExplainer(await requireFeature());
        showFeatureChat();
        const sha = String(message.sha || "").slice(0, 7);
        await answerOrSend(`About ${sha}${message.step !== null && message.step !== undefined ? ` (step #${message.step})` : ""}: ${message.text}`);
        return;
      }
      case "jumpTo": {
        // Review's "Show": scroll the chat back to this commit's explanation (posting it first if it is not there).
        const row = status?.history.find((r) => r.commit === message.sha);
        if (row && !explainer.presented(row.commit)) {
          lastPresented = undefined;
          await presentCommit(row, undefined, true); // asked for: always the full text
          await postChat();
        }
        showFeatureChat();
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
        draft = { id: Date.now(), sha, action: message.action, text: message.text, reason: message.reason };
        selected = undefined;
        reviewView.reveal();
        break;
      }
      case "install":
        await installMissing(message.name);
        break;
      case "recheck":
        await check();
        break;
      case "openQuizLine": {
        // The signoff card's missed question: the file as it was at that commit, at the question's lines.
        const where = parseWhere(String(message.where ?? ""));
        if (where && message.commit) {
          await vscode.window.showTextDocument(fileAt(message.commit, where.file), {
            viewColumn: await filesColumn(),
            preview: true,
            selection: new vscode.Range(where.start - 1, 0, where.end - 1, 0),
          });
        }
        break;
      }
      case "openLine":
        if (shown) {
          await openFile(shown.show, message.path, notes, message.line);
        }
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
        if (!(await c.currentFeature(context.workspaceState).catch(() => undefined))) {
          await onChatList({ type: "openGeneral" }); // nothing to build yet: talk in a General chat
          return;
        }
        showFeatureChat();
        return;
      case "finishInterview": {
        // The engineer has heard enough questions: grill-me stops and writes the plan, open points as risks.
        await startExplainer(await requireFeature());
        showFeatureChat();
        explainer.send("That's enough questions. Write the plan now: put anything still open in it as a risk or " +
          "an acceptance line, and list those under Open questions in the preamble.");
        break;
      }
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
    showError(err);
  }
  await refresh();
}

// --- activation ----------------------------------------------------------------------------------------

export function activate(ctx: vscode.ExtensionContext): void {
  context = ctx;
  const coreReady = setup(ctx).catch((err) => vscode.window.showErrorMessage(`Explain: ${err.message}`));
  c.setReady(coreReady);
  const channel = vscode.window.createOutputChannel("Explain");
  const log = {
    append: (text: string) => { remember(text); channel.append(text); },
    appendLine: (text: string) => { remember(text); channel.appendLine(text); },
  };
  outLog = log;
  explainer = new Explainer(ctx.workspaceState, log);
  writer = new Explainer(ctx.workspaceState, log);
  quizzer = new Explainer(ctx.workspaceState, log);
  general = new Explainer(ctx.workspaceState, log);
  general.onDidChange(() => viewing.kind === "general" && void postChat());
  general.onDidDraft(() => viewing.kind === "general" && void postChat());
  quizzer.onDidChange(() => void collectPreparedQuiz());
  notes = new Notes(async (question) => {
    showFeatureChat();
    return explainer.send(question);
  });
  quizBox = new QuizBox(notes, (text) => void answerOrSend(text));
  ctx.subscriptions.push(quizBox);
  commitsView = new View(ctx.extensionUri, "commits", onMessage);
  reviewView = commitsView.pane("review"); // Review is drawn below the graph, in the same view: one scroll, no splitter
  chatView = new ChatPanel(ctx.extensionUri, onMessage);
  settingsView = new SettingsPanel(ctx.extensionUri, onSettings);
  commitsView.resolved = () => widenSidebarOnce();

  const command = (name: string, fn: (...args: any[]) => Promise<unknown>) =>
    ctx.subscriptions.push(
      vscode.commands.registerCommand(`explain.${name}`, async (...args: any[]) => {
        try {
          await fn(...args);
        } catch (err) {
          showError(err);
        } finally {
          await refresh();
        }
      }),
    );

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
  command("showChat", async () => {
    // No feature open: the chat opens on a General chat, so there is always someone to talk to.
    if (!(await c.currentFeature(context.workspaceState).catch(() => undefined)) && viewing.kind === "live") {
      await onChatList({ type: "openGeneral" });
    }
    chatView.reveal();
  });
  command("reportProblem", reportProblem);
  command("installMissing", async (name?: string) => installMissing(name));
  command("restartExplainer", async () => {
    explainer.reset();
    writer.reset();
    quizzer.reset();
    prepared.clear();
    lastPoke = "";
    writerTries.clear();
    writerProblem = "";
    writerStarts = 0;
    lastPresented = undefined;
    await context.workspaceState.update(`explain.walked.${await requireFeature()}`, []); // walk the current one again
    await startExplainer(await requireFeature());
  });
  command("refresh", async () => undefined);
  command("explainAgain", async () => explainAgain());
  command("stopChat", async () => (viewing.kind === "general" ? general : explainer).interrupt());

  command("openPlan", async () => {
    const file = path.join(await c.sharedDir(await requireFeature()), "scoping.md");
    await vscode.window.showTextDocument(vscode.Uri.file(file), { preview: true, viewColumn: await filesColumn() });
  });

  command("steer", async () => {
    const text = await vscode.window.showInputBox({ prompt: "Steer: a standing instruction for the coder", ignoreFocusOut: true });
    if (text?.trim()) {
      const result = await c.cli(["steer", text, "--feature", await requireFeature()]);
      vscode.window.setStatusBarMessage(`Explain: steer recorded as ${result.entry}`, 4000);
    }
  });

  ctx.subscriptions.push(
    vscode.workspace.onDidChangeConfiguration((e) => {
      if ((e.affectsConfiguration("explain.you") || e.affectsConfiguration("explain.explainer.detail") ||
          e.affectsConfiguration("explain.explainer.familiarity")) && explainer.running) {
        // Applies from the next message on; the session keeps its context (no restart).
        explainer.send(`My preferences changed. ${aboutEngineer()} Reply with "Noted." only.`,
          { hidden: true, quiet: true, label: "Updating your preferences…" });
      }
    }),
  );
  command("attest", attest);
  // Highlight code in any file: the answer comes in a box at those lines (selection.ts), apart from the chat.
  const highlights = new Highlights({
    cwd: (uri) => {
      try {
        return c.root();
      } catch {
        return uri.scheme === "file" ? path.dirname(uri.fsPath) : process.cwd(); // no folder open
      }
    },
    about: aboutEngineer,
    quiz: openQuizQuestion,
  }, channel);
  ctx.subscriptions.push(highlights);
  command("explainSelection", () => highlights.explain(false));
  command("askAboutSelection", () => highlights.explain(true));
  command("selectionReply", (reply: vscode.CommentReply) => highlights.reply(reply));
  command("replyNote", async (reply: vscode.CommentReply) => notes.reply(reply));

  ctx.subscriptions.push(
    channel,
    notes,
    { dispose: () => explainer.stop() },
    { dispose: () => writer.stop() },
    { dispose: () => quizzer.stop() },
    { dispose: () => general.stop() },
    explainer.onDidDraft(() => postDraft()),
    explainer.onDidChange(() => {
      postChat();
      postReview();
      askAtTheCode();
      savePlanningBlocks();
      if (!status && explainer.busy !== planningBusy) {
        planningBusy = explainer.busy;
        refresh(); // the planning view's spinner follows grill-me
      }
    }),
    vscode.window.onDidChangeTextEditorVisibleRanges((e) => markRead(e.textEditor)),
    vscode.window.onDidChangeVisibleTextEditors((editors) => editors.forEach(markRead)),
    vscode.window.registerWebviewViewProvider("explain.commits", commitsView),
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
        command: vscode.workspace.getConfiguration("explain").get<string>("claudePath") || "",
        coderModel: agent().coderModel ?? "default",
        explainerModel: agent().explainerModel ?? "default",
        quizModel: vscode.workspace.getConfiguration("explain").get<string>("quizModel") || "default",
      },
      you: you(),
      profiles: PROFILES,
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
          "--set", `max_unverified=${message.max_unverified}`, "--set", `test_command=${message.test_command ?? ""}`,
          "--set", `quiz_questions=${message.quiz_questions}`, "--set", `ponytail=${message.ponytail || "full"}`]);
        if (message.profile && message.profile !== message.currentProfile) {
          await c.cli(["profile", "--set", message.profile]);
        }
        const cfg = vscode.workspace.getConfiguration("explain");
        const target = vscode.ConfigurationTarget.Global;
        await cfg.update("coderModel", message.coderModel || "default", target);
        await cfg.update("explainerModel", message.explainerModel || "default", target);
        await cfg.update("quizModel", message.quizModel || "default", target);
        await cfg.update("claudePath", message.command || "", target);
        if (message.you) {
          await cfg.update("you.profile", message.you.profile, target);
          await cfg.update("you.about", message.you.about, target);
          await cfg.update("explainer.detail", message.you.detail, target);
          await cfg.update("explainer.familiarity", message.you.familiarity, target);
          await cfg.update("explainer.walkthrough", message.you.walkthrough, target);
          await cfg.update("explainer.fullInChat", message.you.fullInChat !== false, target);
          await cfg.update("explainer.summaryStyle", message.you.summaryStyle === "paragraph" ? "paragraph" : "bullets", target);
        }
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
      case "install":
        await installMissing(message.name);
        break;
      case "openConfig":
        await vscode.window.showTextDocument(vscode.Uri.file(path.join(c.root(), ".explain", "config.json")));
        return;
    }
  } catch (err) {
    showError(err);
  }
  await postSettings();
  await refresh();
}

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

/** Requirements that failed the last check, for the sidebar's setup screen and banner. */
function missing(): { name: string; fix: string; install?: string }[] {
  return checked().filter((r) => !r.ok).map((r) => ({ name: r.name, fix: r.fix, install: r.install }));
}

/** Installs a missing requirement (the first installable one when no name is given) in a terminal the engineer
 * watches, then offers a reload so Explain starts again with it. */
async function installMissing(name?: string): Promise<void> {
  const req = checked().find((r) => !r.ok && r.install && (!name || r.name === name));
  if (!req?.install) {
    vscode.window.showWarningMessage(`Explain: no automatic install for ${name ?? "this"}. ${checked().find((r) => !r.ok)?.fix ?? ""}`);
    return;
  }
  const term = vscode.window.createTerminal({ name: `Explain: install ${req.name}` });
  term.show(false);
  term.sendText(req.install);
  const pick = await vscode.window.showInformationMessage(
    `Explain: setting up ${req.name} in the terminal. When it finishes, reload the window.`, "Reload window", "Check again");
  if (pick === "Reload window") {
    await vscode.commands.executeCommand("workbench.action.reloadWindow");
  } else if (pick === "Check again") {
    const still = (await check()).filter((r) => !r.ok);
    if (still.length) {
      vscode.window.showWarningMessage(`Explain: still missing ${still.map((r) => r.name).join(", ")}.`);
    } else {
      await vscode.commands.executeCommand("workbench.action.reloadWindow");
    }
  }
}

async function boot(): Promise<void> {
  // Open the Explain sidebar every time the extension starts; the engineer can close it.
  vscode.commands.executeCommand("workbench.view.extension.explain").then(undefined, () => undefined);
  // Every start: check what Explain needs, and say what is missing.
  const failed = (await check()).filter((r) => !r.ok);
  if (failed.length) {
    // Offer to install the first one we know how to install; the rest are listed in Settings.
    const installable = failed.find((r) => r.install);
    const buttons = installable ? [installable.action ?? `Install ${installable.name}`, "Open Settings"] : ["Open Settings"];
    vscode.window.showWarningMessage(`Explain: missing ${failed.map((r) => r.name).join(", ")}. ${(installable ?? failed[0]).fix}`,
      ...buttons).then((pick) => {
      if (pick === "Open Settings") {
        vscode.commands.executeCommand("explain.settings");
      } else if (pick && installable) {
        vscode.commands.executeCommand("explain.installMissing", installable.name);
      }
    });
    await refresh();
    if (failed.some((r) => r.name === "Python 3.10+")) {
      return; // nothing below can run without the core
    }
  }
  try {
    const version = (await c.coreVersion()).contract;
    if (version !== c.CONTRACT) {
      vscode.window.showErrorMessage(`Explain: the core speaks contract ${version}; this extension needs ${c.CONTRACT}.`);
      return;
    }
  } catch (err) {
    showError(new Error(`cannot run the core: ${(err as Error).message.split("\n")[0]}. It needs Python 3.10+ ` +
      "(python3 or python on PATH); explain.pythonPath overrides it."));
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
  // A skill is stale when its SKILL.md differs, or when this extension has docs for it that the repository lacks.
  const docs = (dir: string) => (fs.existsSync(dir) ? fs.readdirSync(dir).filter((f) => f.endsWith(".md")) : []);
  const stale = ["explain-grill-me", "explain-code", "explain-review"].filter((name) =>
    read(path.join(repo, ".claude", "skills", name, "SKILL.md")) !== read(path.join(bundledSkills, name, "SKILL.md")) ||
    docs(path.join(bundledSkills, name, "docs")).some((f) => !fs.existsSync(path.join(repo, ".claude", "skills", name, "docs", f))));
  if (!stale.length) {
    return;
  }
  const pick = await vscode.window.showInformationMessage(
    `Explain: this repository's ${stale.join(", ")} differ from the ones in this extension (${context.extension.packageJSON.version}). Replace them with this extension's?`,
    { detail: "Copies this extension's skills into .claude/skills/ and commits them. If the repository's copies are newer (another teammate's build, or the Explain repository itself), don't: this would replace them with older ones. Nothing is pushed." },
    "Replace and commit",
  );
  if (pick === "Replace and commit") {
    try {
      await c.cli(["init", "--commit"]);
      vscode.window.setStatusBarMessage("Explain: skills updated", 4000);
    } catch (err) {
      showError(err);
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
