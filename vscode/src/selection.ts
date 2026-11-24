// Highlight code in any file and get it explained, in a box at those lines (issue 12). Each box is its own short,
// read-only Claude Code session, apart from the Explainer chat: it works with no feature running, and in the middle
// of a quiz round without disturbing it (the quiz's open question is passed along, never answered). A reply in the
// box asks a follow-up in the same session.
import { ChildProcess, spawn } from "child_process";
import * as path from "path";
import * as vscode from "vscode";
import { DEFAULT_QUESTION, highlightPrompt, readResult } from "./ask";
import { agent } from "./core";

const TOOLS = ["Read", "Grep", "Glob"];
const TIMEOUT_MS = 5 * 60 * 1000;

export type HighlightContext = {
  /** The folder the session reads from: the open repository, else the file's own folder. */
  cwd(uri: vscode.Uri): string;
  /** The engineer's preferences (detail, familiarity), for the session's system prompt. */
  about(): string;
  /** The open quiz question, while one is, so the answer never gives it away. */
  quiz(): string | undefined;
};

export class Highlights implements vscode.Disposable {
  readonly controller = vscode.comments.createCommentController("explain-selection", "Explain this");
  private readonly sessions = new WeakMap<vscode.CommentThread, { session?: string; cwd: string; where: string }>();
  private readonly running = new Set<ChildProcess>();

  constructor(private readonly context: HighlightContext, private readonly log: vscode.OutputChannel) {
    this.controller.options = { prompt: "Ask a follow-up", placeHolder: "Ask about this code…" };
  }

  /** "Explain this" (ask = false) or "Ask about this…" on the selection, or the cursor's line when nothing is selected. */
  async explain(ask: boolean): Promise<void> {
    const editor = vscode.window.activeTextEditor;
    if (!editor) {
      throw new Error("Open a file and highlight some code first.");
    }
    const doc = editor.document;
    const sel = editor.selection;
    // Whole lines: a selection ending at column 0 of the next line stops on the line before.
    const last = sel.end.line > sel.start.line && sel.end.character === 0 ? sel.end.line - 1 : sel.end.line;
    const lines = new vscode.Range(sel.start.line, 0, last, doc.lineAt(last).text.length);
    const code = doc.getText(sel.isEmpty ? doc.lineAt(sel.active.line).range : sel);
    if (!code.trim()) {
      throw new Error("Highlight some code to explain.");
    }
    const where = describe(doc.uri, lines.start.line + 1, lines.end.line + 1);
    let question: string | undefined;
    if (ask) {
      question = (await vscode.window.showInputBox({
        prompt: `Ask about ${where}`,
        placeHolder: DEFAULT_QUESTION,
        ignoreFocusOut: true,
      }))?.trim();
      if (!question) {
        return;
      }
    }
    const thread = this.controller.createCommentThread(doc.uri, lines, [
      comment(question || "Explain this.", "You"),
    ]);
    thread.label = `Explain · ${where}`;
    thread.canReply = true;
    thread.collapsibleState = vscode.CommentThreadCollapsibleState.Expanded;
    const cwd = this.context.cwd(doc.uri);
    this.sessions.set(thread, { cwd, where });
    await this.answer(thread, highlightPrompt({ where, code, question, quiz: this.context.quiz() }));
  }

  /** A reply typed in a box: a follow-up in that box's session. */
  async reply(reply: vscode.CommentReply): Promise<void> {
    const text = reply.text.trim();
    const known = this.sessions.get(reply.thread);
    if (!text || !known) {
      return;
    }
    reply.thread.comments = [...reply.thread.comments, comment(text, "You")];
    const quiz = this.context.quiz();
    const prompt = quiz
      ? `${text}\n\n(The pre-flight check question is still open: "${quiz.trim()}". Do not say or hint whether it is true or false.)`
      : text;
    await this.answer(reply.thread, prompt);
  }

  /** Runs one turn and puts its answer in the box, after a "Thinking…" line that it replaces. */
  private async answer(thread: vscode.CommentThread, prompt: string): Promise<void> {
    const known = this.sessions.get(thread)!;
    const before = thread.comments;
    thread.comments = [...before, comment("*Thinking…*", "Explain")];
    thread.canReply = false;
    const result = await this.run(prompt, known.cwd, known.session);
    if (result.session) {
      known.session = result.session;
    }
    thread.comments = [...before, comment(result.error ? `⚠️ ${result.error}` : result.text, "Explain")];
    thread.canReply = true;
  }

  private run(prompt: string, cwd: string, session?: string): Promise<{ text: string; session?: string; error?: string }> {
    const { command: claude, explainerModel } = agent();
    const about = this.context.about();
    const args = [
      "-p",
      "--output-format", "json",
      "--permission-mode", "dontAsk",
      ...(explainerModel ? ["--model", explainerModel] : []),
      "--strict-mcp-config",
      "--tools", ...TOOLS,
      "--allowedTools", ...TOOLS,
      ...(session ? ["--resume", session] : []),
      ...(about ? ["--append-system-prompt", about] : []),
    ];
    return new Promise((resolve) => {
      let stdout = "";
      let stderr = "";
      const proc = spawn(claude, args, { cwd, env: process.env });
      this.running.add(proc);
      const timer = setTimeout(() => proc.kill(), TIMEOUT_MS);
      proc.stdout?.setEncoding("utf8").on("data", (chunk: string) => (stdout += chunk));
      proc.stderr?.setEncoding("utf8").on("data", (chunk: string) => (stderr += chunk));
      proc.on("error", (err) => {
        clearTimeout(timer);
        this.running.delete(proc);
        resolve({ text: "", error: `Could not start Claude Code (${claude}): ${err.message}` });
      });
      proc.on("close", (code) => {
        clearTimeout(timer);
        this.running.delete(proc);
        if (stderr.trim()) {
          this.log.appendLine(`explain this: ${stderr.trim()}`);
        }
        const result = readResult(stdout);
        resolve(result.error && code !== 0 && !stdout.trim()
          ? { ...result, error: `Claude Code stopped (exit ${code}). ${stderr.trim().split("\n").pop() ?? ""}`.trim() }
          : result);
      });
      proc.stdin?.end(prompt);
    });
  }

  dispose(): void {
    this.running.forEach((proc) => proc.kill());
    this.controller.dispose();
  }
}

/** "src/a.py:12-14", relative to the workspace; a commit's version of a file adds "at commit abc1234". */
function describe(uri: vscode.Uri, start: number, end: number): string {
  const lines = end > start ? `${start}-${end}` : `${start}`;
  if (uri.scheme === "file" || uri.scheme === "untitled") {
    const rel = uri.scheme === "file" ? vscode.workspace.asRelativePath(uri, false) : path.basename(uri.path);
    return `${rel}:${lines}`;
  }
  const commit = /^[0-9a-f]{7,40}/.exec(uri.query)?.[0];
  return `${uri.path.replace(/^\//, "")}:${lines}${commit ? ` at commit ${commit.slice(0, 7)}` : ""}`;
}

function comment(text: string, author: string): vscode.Comment {
  return { body: new vscode.MarkdownString(text), mode: vscode.CommentMode.Preview, author: { name: author } };
}
