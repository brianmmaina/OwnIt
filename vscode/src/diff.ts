// A commit's files in VS Code's own diff editor, with the explanation's Notes pinned to the changed lines.
import * as vscode from "vscode";
import { run, Show } from "./cli";
import { filesColumn } from "./views";

export const SCHEME = "explain-git";

/** explain-git:/<path>?<sha>: the file as it is in that commit ("" when it does not exist there). */
export function fileAt(sha: string, file: string): vscode.Uri {
  return vscode.Uri.from({ scheme: SCHEME, path: `/${file}`, query: sha });
}

export class GitFiles implements vscode.TextDocumentContentProvider {
  async provideTextDocumentContent(uri: vscode.Uri): Promise<string> {
    try {
      return await run("git", ["show", `${uri.query}:${uri.path.slice(1)}`]);
    } catch {
      return "";
    }
  }
}

type Ask = (question: string) => Promise<string>;

/** Notes as comment threads. A reply goes to the explainer, and its answer comes back into the thread. */
export class Notes {
  readonly controller = vscode.comments.createCommentController("explain-notes", "Explain");
  private threads = new Map<string, vscode.CommentThread[]>();

  constructor(private readonly ask: Ask) {
    this.controller.options = { prompt: "Ask the explainer about this", placeHolder: "Why does this change…" };
  }

  show(commit: Show, file: string): void {
    const key = `${commit.commit}:${file}`;
    if (this.threads.has(key)) {
      return;
    }
    const uri = fileAt(commit.commit, file);
    const threads = commit.notes
      .filter((note) => note.file === file)
      .map((note) => {
        const line = Math.max(note.line - 1, 0);
        const thread = this.controller.createCommentThread(uri, new vscode.Range(line, 0, line, 0), [
          comment(note.text, "Explainer"),
        ]);
        thread.label = `${commit.commit.slice(0, 7)} #${commit.step}`;
        thread.canReply = true;
        thread.collapsibleState = vscode.CommentThreadCollapsibleState.Expanded;
        return thread;
      });
    this.threads.set(key, threads);
  }

  async reply(reply: vscode.CommentReply): Promise<void> {
    const thread = reply.thread;
    thread.comments = [...thread.comments, comment(reply.text, "You")];
    const file = thread.uri.path.slice(1);
    const line = (thread.range?.start.line ?? 0) + 1;
    const answer = await this.ask(`About ${file}:${line} in commit ${thread.uri.query.slice(0, 7)}: ${reply.text}`);
    thread.comments = [...thread.comments, comment(answer || "_No answer: see the Explainer view._", "Explainer")];
  }

  clear(): void {
    this.threads.forEach((list) => list.forEach((t) => t.dispose()));
    this.threads.clear();
  }

  dispose(): void {
    this.clear();
    this.controller.dispose();
  }
}

function comment(text: string, name: string): vscode.Comment {
  return { body: new vscode.MarkdownString(text), mode: vscode.CommentMode.Preview, author: { name } };
}

/** Opens one file's diff in the editor group left of the chat, so the chat stays where it is. With a
 * line, the cursor goes to that line of the new version. */
export async function openFile(commit: Show, file: string, notes: Notes, line?: number, keep = false): Promise<void> {
  notes.show(commit, file);
  const title = `${file} (${commit.commit.slice(0, 7)} #${commit.step})`;
  const right = fileAt(commit.commit, file);
  const selection = line ? new vscode.Range(line - 1, 0, line - 1, 0) : undefined;
  await vscode.commands.executeCommand("vscode.diff", fileAt(commit.parent, file), right, title, {
    viewColumn: await filesColumn(),
    preview: !keep,
    preserveFocus: !line,
    selection,
  });
}

/** The redo next to what was rejected: VS Code's multi-file diff from the rejected commit to the redo, over every
 * file either of them changed. */
export async function openCompare(redo: Show, rejected: string, rejectedFiles: string[], notes: Notes): Promise<void> {
  const files = [...new Set([...redo.files.map((f) => f.path), ...rejectedFiles])];
  await filesColumn();
  await vscode.commands.executeCommand("workbench.action.focusFirstEditorGroup");
  await vscode.commands.executeCommand(
    "vscode.changes",
    `Rejected ${rejected.slice(0, 7)} → redo ${redo.commit.slice(0, 7)}`,
    files.map((f) => [fileAt(redo.commit, f), fileAt(rejected, f), fileAt(redo.commit, f)]),
  );
  redo.files.forEach((f) => notes.show(redo, f.path));
}

/** Every file of the commit in VS Code's multi-file diff. */
export async function openAll(commit: Show, notes: Notes): Promise<void> {
  commit.files.forEach((f) => notes.show(commit, f.path));
  await filesColumn();
  await vscode.commands.executeCommand("workbench.action.focusFirstEditorGroup");
  await vscode.commands.executeCommand(
    "vscode.changes",
    `${commit.commit.slice(0, 7)} #${commit.step} ${commit.subject}`,
    commit.files.map((f) => [fileAt(commit.commit, f.path), fileAt(commit.parent, f.path), fileAt(commit.commit, f.path)]),
  );
}
