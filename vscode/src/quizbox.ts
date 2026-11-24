// The approval quiz at the code: when the explainer asks a ```truefalse question, the file opens at its `Where:`
// lines, they are highlighted, and the question sits in a comment box on them. True / False / I don't know are the
// box's buttons, the reply field is the optional why, and a quick pick asks how sure. The answer goes to the
// explainer exactly like the chat card's, so the chat keeps the whole quiz and can still be answered there.
import * as vscode from "vscode";
import { Show } from "./cli";
import { fileAt, Notes } from "./diff";
import { filesColumn } from "./views";

// answer, round and kind are for the extension, which records the answers itself; the engineer never sees `answer`.
// whenTrue / whenFalse: the explainer writes both versions of the claim, and the extension picks one by chance
// (pickStatements), so whether the right answer is True or False is really random, not the model's habit.
export type TrueFalse = {
  scope: string; explanation: string; where: string; statement: string; answer: string; round: number; kind: string;
  whenTrue?: string; whenFalse?: string;
  // A multiple-choice question (a ```choice block, used for retests): the explainer writes the right option and the
  // wrong ones; shuffleChoices puts them in random order, so the right letter is chance too.
  choice?: { question: string; right: string; wrong: string[]; options: string[] };
};

/** Orders each multiple-choice question's options at random: sets `choice.options` ("A) …") and `answer` (a letter). */
export function shuffleChoices(questions: TrueFalse[], random: () => number = Math.random): void {
  for (const q of questions) {
    if (!q.choice) continue;
    const all = [q.choice.right, ...q.choice.wrong];
    for (let i = all.length - 1; i > 0; i--) {
      const j = Math.floor(random() * (i + 1));
      [all[i], all[j]] = [all[j], all[i]];
    }
    q.choice.options = all.map((text, i) => `${String.fromCharCode(65 + i)}) ${text}`);
    q.answer = String.fromCharCode(65 + all.indexOf(q.choice.right)).toLowerCase();
    q.statement = `${q.choice.question} ${q.choice.options.join(" ")}`;
  }
}

/** For every question written as a True/False pair, picks which version is shown: about half of the round true and
 * half false (an odd one decided by chance), in random order. Sets `statement` and `answer`. */
export function pickStatements(questions: TrueFalse[], random: () => number = Math.random): void {
  const pairs = questions.filter((q) => q.whenTrue && q.whenFalse);
  const truths = pairs.map((_, i) => i < Math.floor(pairs.length / 2) || (i === Math.floor(pairs.length / 2) &&
    pairs.length % 2 === 1 && random() < 0.5));
  for (let i = truths.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [truths[i], truths[j]] = [truths[j], truths[i]];
  }
  pairs.forEach((q, i) => {
    q.statement = truths[i] ? q.whenTrue! : q.whenFalse!;
    q.answer = truths[i] ? "true" : "false";
  });
}

/** The ```truefalse and ```choice blocks in an explainer message, in order. */
export function trueFalseBlocks(text: string): TrueFalse[] {
  const out: TrueFalse[] = [];
  for (const match of text.matchAll(/```(truefalse|choice)[^\n]*\n([\s\S]*?)```/g)) {
    const fields: Record<string, string> = {};
    const wrong: string[] = [];
    for (const line of match[2].split("\n")) {
      const m = /^\s*(Scope|Explanation|Where|Statement|Answer|Round|Kind|True|False|Question|Right|Wrong):\s*(.*)$/i.exec(line);
      if (m && m[1].toLowerCase() === "wrong") wrong.push(m[2].trim());
      else if (m) fields[m[1].toLowerCase()] = m[2].trim();
    }
    if (match[1] === "choice") {
      if (fields.question && fields.right && wrong.length) {
        out.push({ scope: fields.scope ?? "", explanation: fields.explanation ?? "", where: fields.where ?? "",
          statement: fields.question, answer: "", round: Number(fields.round) || 2, kind: (fields.kind ?? "retest-missed").toLowerCase(),
          choice: { question: fields.question, right: fields.right, wrong, options: [] } });
      }
      continue;
    }
    if (fields.statement || (fields.true && fields.false)) {
      out.push({ scope: fields.scope ?? "", explanation: fields.explanation ?? "", where: fields.where ?? "",
        statement: fields.statement ?? "", answer: (fields.answer ?? "").toLowerCase(), round: Number(fields.round) || 1,
        kind: (fields.kind ?? "first").toLowerCase(), whenTrue: fields.true, whenFalse: fields.false });
    }
  }
  return out;
}

/** "src/a.py:40-44" → { file, start, end } (1-based, inclusive), or null. */
export function parseWhere(where: string): { file: string; start: number; end: number } | null {
  const m = /^(.+?):(\d+)(?:-(\d+))?$/.exec(where.trim());
  if (!m) return null;
  const start = Number(m[2]);
  const end = Math.max(start, Number(m[3] ?? m[2]));
  return { file: m[1].replace(/^\.?\//, ""), start, end };
}

const SURE = ["Guess", "Fairly sure", "Sure"];

export class QuizBox {
  readonly controller = vscode.comments.createCommentController("explain-quiz", "Explain pre-flight check");
  // One colour, unlike anything in a diff: an amber band with a strong left bar on the lines the question is about.
  private readonly highlight = vscode.window.createTextEditorDecorationType({
    backgroundColor: "rgba(255, 184, 0, 0.16)",
    borderColor: "rgba(255, 184, 0, 0.9)",
    borderStyle: "solid",
    borderWidth: "0 0 0 3px",
    isWholeLine: true,
    overviewRulerColor: "rgba(255, 184, 0, 0.9)",
    overviewRulerLane: vscode.OverviewRulerLane.Full,
  });
  private thread: vscode.CommentThread | undefined;
  private range: { uri: vscode.Uri; range: vscode.Range } | undefined;
  private asked = new Set<string>(); // questions already put in a box, so a redraw of the chat does not reopen them
  private readonly subscriptions: vscode.Disposable[] = [];

  constructor(private readonly notes: Notes, private readonly send: (text: string) => void) {
    this.controller.options = { prompt: "Why (optional)", placeHolder: "Why you think so…" };
    this.subscriptions.push(
      vscode.commands.registerCommand("explain.quizTrue", (reply: vscode.CommentReply) => this.answer(reply, "True")),
      vscode.commands.registerCommand("explain.quizFalse", (reply: vscode.CommentReply) => this.answer(reply, "False")),
      vscode.commands.registerCommand("explain.quizDontKnow", () => this.answerDontKnow()),
      vscode.window.onDidChangeVisibleTextEditors(() => this.paint()),
    );
  }

  /** Puts the question in a box at its lines (once per question). `number` and `total` label it. */
  async ask(commit: Show, q: TrueFalse, number: number, total: number, results: boolean[] = []): Promise<void> {
    const key = `${commit.commit}:${q.where}:${q.statement}`;
    if (this.asked.has(key)) return;
    this.asked.add(key);
    this.clear();
    const where = parseWhere(q.where);
    const file = where && commit.files.some((f) => f.path === where.file) ? where : null;
    if (!file) return; // no lines in this commit to point at: the chat card asks it
    // The file as it is after the commit, on its own: no diff, so no removed lines and no green, only the question's
    // lines highlighted.
    const uri = fileAt(commit.commit, file.file);
    const range = new vscode.Range(file.start - 1, 0, file.end - 1, 0);
    await vscode.window.showTextDocument(uri, {
      viewColumn: await filesColumn(),
      preview: true,
      preserveFocus: false,
      selection: new vscode.Range(file.start - 1, 0, file.start - 1, 0),
    });
    vscode.window.activeTextEditor?.revealRange(range, vscode.TextEditorRevealType.InCenterIfOutsideViewport);
    const scope = q.scope ? ` · ${q.scope}` : "";
    // Progress pills: green right, red wrong, the current one ringed, the rest empty; then the score so far.
    const pills = total
      ? Array.from({ length: total }, (_, i) => (i < results.length ? (results[i] ? "🟢" : "🔴") : i === results.length ? "🔘" : "⚪")).join(" ")
      : "";
    const score = results.length ? ` · ${results.filter(Boolean).length} of ${results.length} right so far` : "";
    // At the code: only the explanation, just above the highlighted lines. The question and the answer buttons are in
    // the chat alone, so the quiz is never shown twice.
    void pills;
    void score;
    const lines = `${file.start}${file.end > file.start ? `-${file.end}` : ""}`;
    const body = new vscode.MarkdownString(
      `**What this code does** · question ${number}${total ? ` of ${total}` : ""}${scope}\n\n${q.explanation}\n\n` +
      `*The highlighted lines below (${lines}) show it. Answer the question in the Explain chat.*`,
    );
    const above = Math.max(file.start - 2, 0); // a comment box sits under its line: anchor it on the line above
    this.thread = this.controller.createCommentThread(uri, new vscode.Range(above, 0, above, 0), [
      { body, mode: vscode.CommentMode.Preview, author: { name: "Explain" } },
    ]);
    this.thread.label = `Pre-flight · ${commit.commit.slice(0, 7)} #${commit.step}`;
    this.thread.contextValue = "explainQuizExplanation";
    this.thread.canReply = false;
    this.thread.collapsibleState = vscode.CommentThreadCollapsibleState.Expanded;
    this.range = { uri, range };
    this.paint();
  }

  private async answer(reply: vscode.CommentReply, choice: "True" | "False"): Promise<void> {
    const sure = await vscode.window.showQuickPick(SURE, { title: `${choice}: how sure are you?`, ignoreFocusOut: true });
    if (!sure) return; // closed the pick: the question stays open
    const why = reply.text.trim();
    this.done(`You: ${choice} (${sure.toLowerCase()})${why ? `. ${why}` : ""}`);
    this.send(`${choice}\nConfidence: ${sure.toLowerCase()}${why ? `\nWhy: ${why}` : ""}`);
  }

  private answerDontKnow(): void {
    this.done("You: I don't know.");
    this.send("I don't know.");
  }

  /** Shows the answer in the box and closes it for replies; the highlight goes. */
  private done(text: string): void {
    if (!this.thread) return;
    this.thread.comments = [...this.thread.comments,
      { body: new vscode.MarkdownString(text), mode: vscode.CommentMode.Preview, author: { name: "You" } }];
    this.thread.canReply = false;
    this.thread.contextValue = "explainQuizAnswered";
    this.range = undefined;
    this.paint();
  }

  /** The question's lines highlighted in every visible editor showing that file at that commit. */
  private paint(): void {
    for (const editor of vscode.window.visibleTextEditors) {
      const here = this.range && editor.document.uri.toString() === this.range.uri.toString();
      editor.setDecorations(this.highlight, here ? [this.range!.range] : []);
    }
  }

  /** Removes the box and the highlight (the quiz ended, or the next question replaces it). */
  clear(): void {
    this.thread?.dispose();
    this.thread = undefined;
    this.range = undefined;
    this.paint();
  }

  /** A new quiz: questions may repeat across attempts, so forget which were asked. */
  reset(): void {
    this.asked.clear();
    this.clear();
  }

  dispose(): void {
    this.clear();
    this.highlight.dispose();
    this.controller.dispose();
    this.subscriptions.forEach((s) => s.dispose());
  }
}
