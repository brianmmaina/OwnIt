// Running the `explain` CLI and git (docs/CONTRACT.md section 4, contract 3), and which feature is selected.
import { execFile } from "child_process";
import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";

export const CONTRACT = 3;

export type Row = {
  commit: string;
  step: number | null;
  resolves: string | null;
  subject: string;
  explained: boolean;
  verdict: "approve" | "patch" | "reject" | null;
  on_b?: boolean;
};
export type Entry = {
  id: string;
  kind: "patch" | "reject" | "steer";
  step: number | null;
  sha: string | null;
  by: string;
  note: string;
  resolved_by: string | null;
};
export type Interview = { assessment: "pass" | "fail"; b: string; t: string; summary: string; current: boolean };
export type Status = {
  feature: string;
  target: string;
  refs: { b: string; a: string };
  pending: Row[];
  history: Row[];
  open: Entry[];
  rejected: Entry[];
  done: boolean;
  interview: Interview | null;
  coder: { message: string; t: string; tool: string | null; command: string | null } | null;
  progress: {
    total: number;
    on_b: number;
    working_on: { kind: "fix"; entry: Entry } | { kind: "waiting" } | { kind: "step"; number: number; title: string } | null;
  };
  window: { unreviewed: number; max: number };
};
export type Show = {
  commit: string;
  parent: string;
  subject: string;
  step: number | null;
  resolves: string | null;
  title: string | null;
  explanation: string | null;
  notes: { file: string; line: number; text: string }[];
  verdict: { action: string; by: string; t: string; entry: string | null } | null;
  files: { path: string; status: "added" | "modified" | "deleted"; added: number; removed: number }[];
  symbols: { name: string; kind: string; file: string; line: number; end: number; change: "new" | "edited" }[];
  used_by: { symbol: string; file: string; line: number; text: string }[];
  tests: { changed: string[]; covering: string[] };
  plan: { depends_on?: number[]; needed_by?: number[]; touches?: string[]; outside_touches?: string[] };
};

export function root(): string {
  const folder = vscode.workspace.workspaceFolders?.[0];
  if (!folder) {
    throw new Error("Open the repository folder first.");
  }
  return folder.uri.fsPath;
}

export function run(cmd: string, args: string[], input?: string, cwd = root()): Promise<string> {
  return new Promise((resolve, reject) => {
    const child = execFile(cmd, args, { cwd, maxBuffer: 32 * 1024 * 1024 }, (err, stdout, stderr) => {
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

function explainCommand(): [string, string[]] {
  const python = vscode.workspace.getConfiguration("explain").get<string>("pythonPath");
  return python ? [python, ["-m", "explain"]] : ["explain", []];
}

/** One CLI call; resolves with its JSON, rejects with its error message. */
export async function cli<T = any>(args: string[], input?: string): Promise<T> {
  const [cmd, pre] = explainCommand();
  const out = await run(cmd, [...pre, ...args, "--json"], input);
  const result = JSON.parse(out);
  if (!result.ok) {
    throw new Error(result.error);
  }
  return result;
}

export async function contract(): Promise<number> {
  const [cmd, pre] = explainCommand();
  return JSON.parse(await run(cmd, [...pre, "--version", "--json"])).contract;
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
