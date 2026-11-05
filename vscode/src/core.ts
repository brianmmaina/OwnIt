// The bundled core: the VSIX carries the Python package (core/explain) and the skills (skills/), so the
// extension works in any repository without `pip install`. The core is standard library only, so any Python 3.10+
// runs it. On activation this finds that Python and writes two tiny `explain` launchers (cmd and sh) into the
// extension's storage, then puts them first on PATH: for the CLI calls the panel makes, for the agents it spawns,
// and (through the terminal environment) for the coder and the hooks Claude Code runs. Setting
// `explain.pythonPath` still overrides all of this, for working on the core itself.
import { execFile } from "child_process";
import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";

export type Core = { python: string; pythonPath: string; bin: string } | null;
export type Requirement = { name: string; ok: boolean; detail: string; fix: string };

let requirements: Requirement[] = [];

/** The last requirements check, for the settings page and the sidebar. */
export function checked(): Requirement[] {
  return requirements;
}

function version(cmd: string, args: string[]): Promise<string | null> {
  return new Promise((resolve) => {
    // A bare name on Windows may be a .cmd shim (npm installs claude that way), which only a shell can run.
    const shell = process.platform === "win32" && !/[\\/]/.test(cmd);
    execFile(cmd, args, { timeout: 15000, shell }, (err, stdout, stderr) => {
      resolve(err ? null : (String(stdout).trim() || String(stderr).trim()).split(/\r?\n/)[0]);
    });
  });
}

/** The agent tool and model settings (Settings page; VS Code user settings). "default" leaves the choice to the tool. */
export function agent(): { tool: string; command: string; coderModel: string | null; explainerModel: string | null } {
  const cfg = vscode.workspace.getConfiguration("explain");
  const model = (key: string) => {
    const value = cfg.get<string>(key) || "default";
    return value === "default" ? null : value;
  };
  return {
    tool: cfg.get<string>("agent") || "claude-code",
    command: cfg.get<string>("claudePath") || "claude",
    coderModel: model("coderModel"),
    explainerModel: model("explainerModel"),
  };
}

/** Python 3.10+, git and the agent tool: what Explain needs at run time (npm only builds the extension). */
export async function check(): Promise<Requirement[]> {
  const out: Requirement[] = [];
  const python = core?.python ?? vscode.workspace.getConfiguration("explain").get<string>("pythonPath") ?? null;
  const pyVersion = python ? await version(python, ["--version"]) : null;
  out.push({ name: "Python 3.10+", ok: !!pyVersion, detail: pyVersion ? `${pyVersion} (${python})` : "not found",
    fix: "Install Python 3.10 or newer from python.org and make sure python (or py) is on PATH, then reload the window." });
  const gitVersion = await version("git", ["--version"]);
  out.push({ name: "git", ok: !!gitVersion, detail: gitVersion ?? "not found",
    fix: "Install git from git-scm.com, then reload the window." });
  const { command } = agent();
  const claudeVersion = await version(command, ["--version"]);
  out.push({ name: "Claude Code", ok: !!claudeVersion, detail: claudeVersion ? `${claudeVersion} (${command})` : `${command} not found`,
    fix: "Install Claude Code (npm install -g @anthropic-ai/claude-code, or the native installer), sign in once with `claude`, " +
      "or set its path in Explain Settings." });
  out.push({ name: "Git repository", ok: !!vscode.workspace.workspaceFolders?.length && !!(await version("git", ["-C",
    vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? ".", "rev-parse", "--show-toplevel"])),
    detail: vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? "no folder open",
    fix: "Open the folder of a git repository (File > Open Folder), or run git init in it." });
  requirements = out;
  return out;
}

let core: Core = null;

export function bundled(): Core {
  return core;
}

function probe(cmd: string, args: string[]): Promise<string | null> {
  return new Promise((resolve) => {
    execFile(cmd, [...args, "-c", "import sys; print(sys.version_info >= (3, 10)); print(sys.executable)"],
      { timeout: 10000 }, (err, stdout) => {
        const [ok, exe] = String(stdout || "").trim().split(/\r?\n/);
        resolve(!err && ok === "True" && exe ? exe.trim() : null);
      });
  });
}

/** The first Python 3.10+ found: python, python3, then the Windows launcher. */
async function findPython(): Promise<string | null> {
  const candidates: [string, string[]][] = [["python", []], ["python3", []]];
  if (process.platform === "win32") {
    candidates.push(["py", ["-3"]]);
  }
  for (const [cmd, args] of candidates) {
    const exe = await probe(cmd, args);
    if (exe) {
      return exe;
    }
  }
  return null;
}

/** Sets up the bundled core, or returns null when the VSIX has none (a dev checkout) or a pythonPath is set. */
export async function setup(context: vscode.ExtensionContext): Promise<Core> {
  const pythonPath = path.join(context.extensionPath, "core");
  if (vscode.workspace.getConfiguration("explain").get<string>("pythonPath") || !fs.existsSync(path.join(pythonPath, "explain"))) {
    return null;
  }
  const python = await findPython();
  if (!python) {
    vscode.window.showErrorMessage("Explain needs Python 3.10 or newer on PATH (python, python3 or py).");
    return null;
  }
  const bin = path.join(context.globalStorageUri.fsPath, "bin");
  fs.mkdirSync(bin, { recursive: true });
  const slash = (p: string) => p.replace(/\\/g, "/");
  fs.writeFileSync(path.join(bin, "explain.cmd"),
    `@echo off\r\nset "PYTHONPATH=${pythonPath}"\r\nset "PYTHONUTF8=1"\r\n"${python}" -m explain %*\r\n`);
  fs.writeFileSync(path.join(bin, "explain"),
    `#!/bin/sh\nPYTHONUTF8=1 PYTHONPATH='${slash(pythonPath)}' exec '${slash(python)}' -m explain "$@"\n`, { mode: 0o755 });
  const env = context.environmentVariableCollection;
  env.prepend("PATH", bin + path.delimiter);
  env.description = "Puts Explain's `explain` command on PATH for the coder and its hooks.";
  process.env.PATH = bin + path.delimiter + (process.env.PATH ?? ""); // the agents the panel spawns
  core = { python, pythonPath, bin };
  return core;
}
