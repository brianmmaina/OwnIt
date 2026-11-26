// The explain agent as a background Claude Code session on the engineer's own login (docs/FLOW.md "Hosting the
// agents"). Messages go in and events come out as stream-json; the Explainer view shows them as a chat.
// It may read, and run only the explain and git commands below: no edits, no MCP servers, nothing that asks.
import { ChildProcess, spawn } from "child_process";
import { agent } from "./core";
import * as vscode from "vscode";

export const TOOLS = ["Read", "Grep", "Glob", "Bash"];
export const ALLOWED = [
  "Read",
  "Grep",
  "Glob",
  "Bash(explain status:*)",
  "Bash(explain show:*)",
  "Bash(explain explanation:*)",
  "Bash(explain interview:*)",
  "Bash(explain quiz:*)",
  "Bash(explain quiz-misses:*)",
  "Bash(explain quiz-log:*)",
  "Bash(explain test:*)",
  "Bash(explain engineer:*)",
  "Bash(git show:*)",
  "Bash(git log:*)",
  "Bash(git diff:*)",
  "Bash(git rev-parse:*)",
];

/** grill-me, before the gate: reads the codebase and hands the spec and plan to the core. It cannot write files,
 * and the hook keeps it off `explain seed` and `explain profile --set` (the engineer's). */
export const PLANNER_ALLOWED = [
  "Read",
  "Grep",
  "Glob",
  "Bash(explain profile:*)",
  "Bash(explain spec:*)",
  "Bash(explain plan save:*)",
  "Bash(explain plan check:*)",
  "Bash(explain plan show:*)",
  "Bash(git log:*)",
  "Bash(git ls-files:*)",
  "Bash(git show:*)",
  "Bash(git rev-parse:*)",
];

/** Which agent this is: the chat's grill-me while the feature is planned, the chat's explainer once it is seeded,
 * or the writer: a second explainer session, never shown, that writes each new commit's explanation in the
 * background so the chat's session is always free for the engineer. */
export type Role = "planner" | "explainer" | "writer" | "quizzer" | "general";

/** workspaceState key of an agent's session or chat. The explainer's keep their old names; a general chat (no
 * feature) is stored under its own id in place of the feature. */
export function chatKey(what: "session" | "chat", feature: string | undefined, role: Role): string {
  return role === "explainer" ? `explain.${what}.${feature}` : `explain.${what}.${role === "planner" ? "plan" : role}.${feature}`;
}

import { describeProgress, Message, newProgress, parseEvent, Progress, trackProgress } from "./events";

export { Message };

/** How a message is sent. hidden: not shown as the engineer's line. quiet: the turn it starts is background work. */
export type SendOptions = { hidden?: boolean; quiet?: boolean; label?: string };
type Turn = { resolve: (text: string) => void; quiet: boolean; label: string };

const DRAFT_MS = 80;

export class Explainer {
  private proc?: ChildProcess;
  private buffer = "";
  private waiting: Turn[] = [];
  private progress: Progress = newProgress();
  /** When the turn now running started (ms), so the chat can show how long it has been working. */
  since = 0;
  readonly messages: Message[] = [];
  feature?: string;
  role: Role = "explainer";
  private changed = new vscode.EventEmitter<void>();
  readonly onDidChange = this.changed.event;
  /** The reply being written right now (not saved); onDidDraft fires at most every DRAFT_MS while it grows. */
  draft = "";
  private drafted = new vscode.EventEmitter<void>();
  readonly onDidDraft = this.drafted.event;
  private draftTimer?: NodeJS.Timeout;
  private stopping = false; // the Stop button was pressed: the turn's "error_during_execution" result is expected
  private cwd = "";
  private about = "";

  constructor(
    private readonly state: vscode.Memento,
    private readonly log: Pick<vscode.OutputChannel, "append" | "appendLine">,
  ) {}

  get running(): boolean {
    return this.proc !== undefined;
  }

  get busy(): boolean {
    return this.waiting.length > 0;
  }

  /** What the explainer is doing now, for the chat's status line. */
  get activity(): string {
    const turn = this.waiting[0];
    return turn ? describeProgress(this.progress, this.draft.length > 0, turn.label) : "";
  }

  /** The current session id, which names its transcript (the attestation's Signoff-Conversation-ID). */
  get session(): string | undefined {
    return this.feature ? this.state.get<string>(this.key("session")) : undefined;
  }

  /** workspaceState keys for this agent's session and chat. The explainer's keep their old names. */
  private key(what: "session" | "chat", feature = this.feature, role = this.role): string {
    return chatKey(what, feature, role);
  }

  /** Starts (or resumes) the explainer, or grill-me, for `feature` in the main checkout. */
  start(feature: string, cwd: string, role: Role = "explainer", about = ""): void {
    if (this.proc && this.feature === feature && this.role === role) {
      return;
    }
    this.stop();
    this.feature = feature;
    this.role = role;
    this.cwd = cwd;
    this.about = about;
    this.messages.length = 0;
    const session = this.state.get<string>(this.key("session"));
    if (session) {
      // The conversation so far, so a reload does not empty the chat.
      this.messages.push(...this.state.get<Message[]>(this.key("chat"), []));
    }
    const { command: claude, explainerModel: chatModel, quizModel } = agent();
    const explainerModel = role === "quizzer" ? quizModel : chatModel;
    const args = [
      "-p",
      "--input-format", "stream-json",
      "--output-format", "stream-json",
      "--verbose",
      "--include-partial-messages",
      "--permission-mode", "dontAsk",
      ...(explainerModel ? ["--model", explainerModel] : []),
      "--strict-mcp-config",
      "--tools", ...TOOLS,
      "--allowedTools", ...(role === "planner" ? PLANNER_ALLOWED : ALLOWED),
      ...(session ? ["--resume", session] : []),
      ...(about ? ["--append-system-prompt", about] : []),
    ];
    this.log.appendLine(`starting: ${claude} ${args.join(" ")}`);
    const proc = spawn(claude, args, { cwd, env: process.env });
    this.proc = proc;
    proc.stdout?.setEncoding("utf8");
    proc.stdout?.on("data", (chunk: string) => this.read(chunk));
    proc.stderr?.on("data", (chunk) => this.log.append(String(chunk)));
    proc.on("error", (err) => this.push({ role: "error", text: `Could not start Claude Code: ${err.message}` }));
    proc.on("exit", (code) => {
      if (this.proc === proc) {
        this.proc = undefined;
        this.waiting.splice(0).forEach((turn) => turn.resolve(""));
        this.push({ role: "info", text: `The explainer stopped (exit ${code}). Send a message to restart it.` });
      }
    });
    if (session) {
      this.changed.fire();
    } else if (role === "planner") {
      this.push({ role: "info", text: `Planning ${feature} with grill-me.` });
      this.write(`/explain-grill-me ${feature}`, { label: "Starting the interview…" });
    } else if (role === "general") {
      this.push({ role: "info", text: "New chat. Ask anything about this repository; no feature is running." });
    } else if (role === "writer" || role === "quizzer") {
      this.write(`/explain-review ${feature}`, { quiet: true, label: "Getting ready…" });
    } else {
      this.push({ role: "info", text: `Explainer started for ${feature}.` });
      this.write(`/explain-review ${feature}`, { quiet: true, label: "Getting ready…" });
    }
  }

  stop(): void {
    const proc = this.proc;
    this.proc = undefined;
    this.waiting.splice(0).forEach((turn) => turn.resolve(""));
    this.draft = "";
    this.stopping = false;
    proc?.kill();
  }

  /** The chat's Stop button: ends the turn now running. Claude Code is asked to interrupt it (as the Agent SDK does);
   * if the turn has not ended a few seconds later, the session is restarted and resumed, so the chat keeps its
   * history and the next message starts a new turn. */
  interrupt(): void {
    const proc = this.proc;
    const turn = this.waiting[0];
    if (!proc?.stdin || !turn || !this.feature) {
      return;
    }
    const request = { type: "control_request", request_id: `stop-${Date.now()}`, request: { subtype: "interrupt" } };
    proc.stdin.write(JSON.stringify(request) + "\n");
    this.stopping = true;
    this.draft = "";
    this.push({ role: "info", text: "Stopped." });
    setTimeout(() => {
      if (this.proc === proc && this.waiting[0] === turn) {
        this.log.appendLine("interrupt: no answer, restarting the session");
        const { feature, cwd, role, about } = this;
        this.stop(); // resolves the waiting turns with ""
        this.start(feature!, cwd, role, about);
      }
    }, 4000);
  }

  /** Forget the saved session so the next start begins fresh. */
  reset(): void {
    if (this.feature) {
      // The conversation is kept, not lost: it moves into the feature's history, which the chat can show again.
      // Only the chat's own agents: the background writer's and quizzer's logs are not conversations.
      if ((this.role === "explainer" || this.role === "planner") &&
          this.messages.some((m) => m.role === "you" || (m.role === "explainer" && !m.quiet))) {
        const stamp = new Date().toLocaleString();
        this.state.update(this.historyKey(), [...this.history(), { role: "info", text: `Earlier session · until ${stamp}` },
          ...this.messages.filter((m) => m.role !== "error")].slice(-600));
      }
      this.state.update(this.key("session"), undefined);
      this.state.update(this.key("chat"), undefined);
    }
    this.stop();
  }

  private historyKey(feature = this.feature): string {
    return `explain.history.${feature}`;
  }

  /** Past sessions' messages for this feature (what reset() archived), oldest first. */
  history(): Message[] {
    return this.feature ? this.state.get<Message[]>(this.historyKey(), []) : [];
  }

  /** Brings the archived history back into the chat, above the current conversation. */
  showHistory(): void {
    const past = this.history();
    if (past.length) {
      this.messages.unshift(...past.map((m) => ({ ...m, quiet: false })), { role: "info", text: "Current session" });
      this.state.update(this.historyKey(), undefined);
      this.save();
      this.changed.fire();
    }
  }

  /** Sends a message; resolves with the text the explainer ends that turn with. */
  send(text: string, options: SendOptions = {}): Promise<string> {
    if (!options.hidden) {
      this.push({ role: "you", text });
    }
    return this.write(text, options);
  }

  private write(text: string, options: SendOptions): Promise<string> {
    if (!this.proc?.stdin) {
      return Promise.resolve("");
    }
    if (!this.waiting.length) {
      this.progress = newProgress(); // a new turn: count its reads from zero
      this.since = Date.now();
    }
    const line = JSON.stringify({ type: "user", message: { role: "user", content: text } });
    this.proc.stdin.write(line + "\n");
    const done = new Promise<string>((resolve) =>
      this.waiting.push({ resolve, quiet: !!options.quiet, label: options.label ?? "Thinking…" }));
    this.changed.fire();
    return done;
  }

  private read(chunk: string): void {
    this.buffer += chunk;
    let newline: number;
    while ((newline = this.buffer.indexOf("\n")) >= 0) {
      const line = this.buffer.slice(0, newline).trim();
      this.buffer = this.buffer.slice(newline + 1);
      if (!line) {
        continue;
      }
      let event: any;
      try {
        event = JSON.parse(line);
      } catch {
        this.log.appendLine(line);
        continue;
      }
      const parsed = parseEvent(event);
      if (parsed.result !== undefined && this.stopping) {
        this.stopping = false;
        parsed.messages = parsed.messages.filter((m) => m.role !== "error"); // stopped, not failed
      }
      trackProgress(this.progress, event);
      if (parsed.session && this.feature) {
        this.state.update(this.key("session"), parsed.session);
      }
      // Background only while every message waiting on an answer is background: Claude Code folds a message sent
      // mid-turn into that turn ("The user sent a new message while you were working"), so a quiz asked for during
      // a quiet explaining turn is answered inside it and must show.
      const quiet = this.waiting.length > 0 && this.waiting.every((turn) => turn.quiet);
      if (parsed.delta !== undefined) {
        if (!quiet) {
          if (!this.draft && parsed.delta) {
            this.changed.fire(); // the status line switches to "Writing…"
          }
          this.draft += parsed.delta;
          this.draftTimer ??= setTimeout(() => {
            this.draftTimer = undefined;
            this.drafted.fire();
          }, DRAFT_MS);
        }
        continue;
      }
      if (parsed.messages.some((m) => m.role === "explainer") || parsed.result !== undefined) {
        this.draft = "";
      }
      parsed.messages.forEach((m) => this.messages.push(quiet || m.role === "tool" ? { ...m, quiet: true } : m));
      if (parsed.result !== undefined) {
        // One result ends the turn and every message folded into it.
        this.waiting.splice(0).forEach((turn) => turn.resolve(parsed.result ?? ""));
      }
      if (parsed.messages.length || parsed.result !== undefined) {
        this.save();
        this.changed.fire();
      }
    }
  }

  /** A message in the explainer's voice that it already wrote (a stored explanation), shown without a model call. */
  say(text: string, commit?: string): void {
    this.push({ role: "explainer", text, commit });
  }

  /** Whether the chat already holds this commit's explanation. */
  presented(commit: string): boolean {
    return this.messages.some((m) => m.role === "explainer" && m.commit === commit);
  }

  /** A divider line in the chat, e.g. which commit is up now. */
  note(text: string, commit?: string): void {
    this.push({ role: "info", text, commit });
  }

  private push(message: Message): void {
    this.messages.push(message);
    this.save();
    this.changed.fire();
  }

  private save(): void {
    if (this.feature) {
      this.state.update(this.key("chat"), this.messages.slice(-300));
    }
  }
}
