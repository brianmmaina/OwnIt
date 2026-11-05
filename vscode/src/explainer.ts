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

/** Which agent the chat is talking to: grill-me while the feature is planned, the explainer once it is seeded. */
export type Role = "planner" | "explainer";

import { Message, parseEvent } from "./events";

export { Message };

/** How a message is sent. hidden: not shown as the engineer's line. quiet: the turn it starts is background work. */
export type SendOptions = { hidden?: boolean; quiet?: boolean; label?: string };
type Turn = { resolve: (text: string) => void; quiet: boolean; label: string };

export class Explainer {
  private proc?: ChildProcess;
  private buffer = "";
  private waiting: Turn[] = [];
  readonly messages: Message[] = [];
  feature?: string;
  role: Role = "explainer";
  private changed = new vscode.EventEmitter<void>();
  readonly onDidChange = this.changed.event;

  constructor(
    private readonly state: vscode.Memento,
    private readonly log: vscode.OutputChannel,
  ) {}

  get running(): boolean {
    return this.proc !== undefined;
  }

  get busy(): boolean {
    return this.waiting.length > 0;
  }

  /** What the explainer is doing now, for the chat's status line. */
  get activity(): string {
    return this.waiting[0]?.label ?? "";
  }

  /** workspaceState keys for this agent's session and chat. The explainer's keep their old names. */
  private key(what: "session" | "chat", feature = this.feature, role = this.role): string {
    return role === "planner" ? `explain.${what}.plan.${feature}` : `explain.${what}.${feature}`;
  }

  /** Starts (or resumes) the explainer, or grill-me, for `feature` in the main checkout. */
  start(feature: string, cwd: string, role: Role = "explainer"): void {
    if (this.proc && this.feature === feature && this.role === role) {
      return;
    }
    this.stop();
    this.feature = feature;
    this.role = role;
    this.messages.length = 0;
    const session = this.state.get<string>(this.key("session"));
    if (session) {
      // The conversation so far, so a reload does not empty the chat.
      this.messages.push(...this.state.get<Message[]>(this.key("chat"), []));
    }
    const { command: claude, explainerModel } = agent();
    const args = [
      "-p",
      "--input-format", "stream-json",
      "--output-format", "stream-json",
      "--verbose",
      "--permission-mode", "dontAsk",
      ...(explainerModel ? ["--model", explainerModel] : []),
      "--strict-mcp-config",
      "--tools", ...TOOLS,
      "--allowedTools", ...(role === "planner" ? PLANNER_ALLOWED : ALLOWED),
      ...(session ? ["--resume", session] : []),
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
      this.write(`/grill-me ${feature}`, { label: "Starting the interview…" });
    } else {
      this.push({ role: "info", text: `Explainer started for ${feature}.` });
      this.write(`/explain-review ${feature}`, { quiet: true, label: "Getting ready…" });
    }
  }

  stop(): void {
    const proc = this.proc;
    this.proc = undefined;
    this.waiting.splice(0).forEach((turn) => turn.resolve(""));
    proc?.kill();
  }

  /** Forget the saved session so the next start begins fresh. */
  reset(): void {
    if (this.feature) {
      this.state.update(this.key("session"), undefined);
      this.state.update(this.key("chat"), undefined);
    }
    this.stop();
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
      if (parsed.session && this.feature) {
        this.state.update(this.key("session"), parsed.session);
      }
      const quiet = this.waiting[0]?.quiet ?? false;
      parsed.messages.forEach((m) => this.messages.push(quiet || m.role === "tool" ? { ...m, quiet: true } : m));
      if (parsed.result !== undefined) {
        this.waiting.shift()?.resolve(parsed.result);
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
