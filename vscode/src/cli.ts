// Running the `explain` CLI and git (docs/CONTRACT.md section 4, contract 3), and which feature is selected.
import { execFile } from "child_process";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import * as vscode from "vscode";
import { bundled } from "./core";

/** Resolves once the bundled core is set up (src/core.ts); every CLI call waits for it. */
let ready: Promise<unknown> = Promise.resolve();
export function setReady(p: Promise<unknown>): void {
  ready = p;
}

export const CONTRACT = 3;

export type Row = {
  commit: string;
  step: number | null;
  resolves: string | null;
  subject: string;
  explained: boolean;
  verdict: "approve" | "patch" | "reject" | null;
  quiz: "pass" | "fail" | null;
  tests_run?: boolean | null;
  on_b?: boolean;
};
export type QuizQuestion = {
  scope: "function" | "file" | "commit";
  explanation: string;
  where: string;
  statement: string;
  answer: string;
  correct: boolean;
  confidence: "guess" | "fairly sure" | "sure" | null;
  why: string;
  t: string;
};
export type QuizRound = { kind: "first" | "retest-missed" | "retest-commit"; t: string; score: string; questions: QuizQuestion[] };
/** `explain quiz-misses`: first-try misses over the approved commits, and how big the signoff interview is. */
export type QuizMisses = {
  quizzed: number; asked: number; missed: number; size: "none" | "refresher" | "full" | "unknown";
  misses: { commit: string; scope: string; where: string; statement: string; answer: string; confidence: string | null; why: string }[];
};
export type Quiz = { result: "pass" | "fail"; t: string; asked: number; missed: number; summary: string; rounds?: QuizRound[] };
export type Entry = {
  id: string;
  kind: "patch" | "reject" | "steer";
  step: number | null;
  sha: string | null;
  reason?: string | null;
  by: string;
  note: string;
  resolved_by: string | null;
};
export type Interview = { assessment: "pass" | "fail"; b: string; t: string; summary: string; current: boolean; attested?: string | null };
export type Status = {
  feature: string;
  target: string;
  refs: { b: string; a: string };
  pending: Row[];
  history: Row[];
  open: Entry[];
  rejected: (Entry & { subject?: string; dropped?: { commit: string; step: number | null; subject: string }[] })[];
  resolved: Entry[];
  done: boolean;
  interview: Interview | null;
  coder: { message: string; t: string; tool: string | null; command: string | null } | null;
  coder_idle?: boolean;
  progress: {
    total: number;
    on_b: number;
    working_on:
      | { kind: "fix"; entry: Entry }
      | { kind: "paused"; entry: Entry }
      | { kind: "waiting" }
      | { kind: "step"; number: number; title: string }
      | null;
    skipped: number[];
  };
  window: { unreviewed: number; ahead: number; max: number };
};
export type Show = {
  replaces?: { commit: string; reason: string | null; note: string } | null;
  tests_run?: { ran?: boolean; passed: boolean; exit_code: number | null; command: string | null; tail: string; seconds: number; t: string; reused?: boolean; scope?: string[]; skipped?: boolean; touched?: boolean } | null;
  acceptance?: { verdict: "met" | "not met" | "unclear"; text: string } | null;
  commit: string;
  parent: string;
  subject: string;
  step: number | null;
  resolves: string | null;
  title: string | null;
  explanation: string | null;
  notes: { file: string; line: number; text: string }[];
  verdict: { action: string; by: string; t: string; entry: string | null } | null;
  quiz: Quiz | null;
  quiz_rounds?: QuizRound[]; // the latest attempt's answers, also while the quiz runs
  quiz_questions?: number; // the quiz_questions setting
  files: { path: string; status: "added" | "modified" | "deleted"; added: number; removed: number }[];
  symbols: { name: string; kind: string; file: string; line: number; end: number; change: "new" | "edited" }[];
  used_by: { symbol: string; file: string; line: number; text: string }[];
  tests: { changed: string[]; covering: string[] };
  plan: { depends_on?: number[]; needed_by?: number[]; touches?: string[]; outside_touches?: string[] };
};

export type Profile = { configured: boolean; id: string; choices: { id: string; summary: string }[] };
export type Config = {
  initialized: boolean;
  settings: { integration_branch: string | null; max_unverified: number; test_command: string | null; quiz_questions?: number; ponytail?: string };
  target: { name: string | null; source: string };
  branches: string[];
};
export type FeatureInfo = { name: string; stage: "planning" | "coding" | "done"; title: string | null };
export type Draft = {
  feature: string;
  plan: { title: string; plan_rev: string; steps: { number: number; title: string; intent: string; touches: string[]; acceptance: string; depends_on: number[]; risk: string | null }[] } | null;
  spec: boolean;
  error: string | null;
};

export function root(): string {
  const folder = vscode.workspace.workspaceFolders?.[0];
  if (!folder) {
    throw new Error("Open the repository folder first.");
  }
  return folder.uri.fsPath;
}

export function run(cmd: string, args: string[], input?: string, cwd = root(), env?: NodeJS.ProcessEnv): Promise<string> {
  return new Promise((resolve, reject) => {
    const child = execFile(cmd, args, { cwd, env, maxBuffer: 32 * 1024 * 1024 }, (err, stdout, stderr) => {
      if (err && !stdout) {
        reject(new Error(stderr.trim() || err.message));
      } else {
        resolve(stdout);
      }
    });
    if (input !== undefined) {
      child.stdin?.end(input);
    }
  });
}

/** How to run the core: explain.pythonPath if set, else the bundled core, else `explain` from PATH. */
function explainCommand(): [string, string[], NodeJS.ProcessEnv | undefined] {
  const python = vscode.workspace.getConfiguration("explain").get<string>("pythonPath");
  if (python) {
    return [python, ["-m", "explain"], undefined];
  }
  const core = bundled();
  if (core) {
    return [core.python, ["-m", "explain"], { ...process.env, PYTHONPATH: core.pythonPath }];
  }
  return ["explain", [], undefined];
}

/** One CLI call; resolves with its JSON, rejects with its error message. */
export async function cli<T = any>(args: string[], input?: string): Promise<T> {
  await ready;
  const [cmd, pre, env] = explainCommand();
  const out = await run(cmd, [...pre, ...args, "--json"], input, root(), env);
  const result = JSON.parse(out);
  if (!result.ok) {
    throw new Error(result.error);
  }
  return result;
}

/** The core's version; runs without a folder open (in the home folder), so boot can check it before one is. */
export async function coreVersion(): Promise<{ version: string; contract: number }> {
  await ready;
  const [cmd, pre, env] = explainCommand();
  const cwd = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? os.homedir();
  return JSON.parse(await run(cmd, [...pre, "--version", "--json"], undefined, cwd, env));
}


export async function gitCommonDir(): Promise<string> {
  const out = (await run("git", ["rev-parse", "--git-common-dir"])).trim();
  return path.resolve(root(), out);
}

export async function sharedDir(feature: string): Promise<string> {
  return path.join(await gitCommonDir(), "explain", feature);
}

export async function features(): Promise<string[]> {
  const dir = path.join(await gitCommonDir(), "explain");
  if (!fs.existsSync(dir)) {
    return [];
  }
  return fs.readdirSync(dir).filter((name) => fs.existsSync(path.join(dir, name, "target")));
}

export async function seeded(feature: string): Promise<boolean> {
  return fs.existsSync(path.join(await sharedDir(feature), "scoping.md"));
}

/** The selected feature: the one saved for this workspace, else the only one there is. */
export async function currentFeature(state: vscode.Memento): Promise<string | undefined> {
  const saved = state.get<string>("explain.feature");
  const all = await features();
  if (saved && all.includes(saved)) {
    return saved;
  }
  return all.length === 1 ? all[0] : undefined;
}
