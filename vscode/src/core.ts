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
/** install: a shell command that installs it (run in a terminal after the engineer clicks Install), when we know one. */
export type Requirement = { name: string; ok: boolean; detail: string; fix: string; install?: string; action?: string };

let requirements: Requirement[] = [];

/** A command's output (stdout, else stderr), or null when it fails. */
function output(cmd: string, args: string[]): Promise<string | null> {
  return new Promise((resolve) => {
    // A bare name on Windows may be a .cmd shim (npm installs claude that way), which only a shell can run.
    const shell = process.platform === "win32" && !/[\\/]/.test(cmd);
    execFile(cmd, args, { timeout: 15000, shell }, (err, stdout, stderr) =>
      resolve(err ? null : String(stdout).trim() || String(stderr).trim()));
  });
}

/** The last requirements check, for the settings page and the sidebar. */
export function checked(): Requirement[] {
  return requirements;
}

async function version(cmd: string, args: string[]): Promise<string | null> {
  return (await output(cmd, args))?.split(/\r?\n/)[0] ?? null;
}

/** Claude Code's command and models (Settings page; VS Code user settings). "default" leaves the choice to it. */
export function agent(): { command: string; coderModel: string | null; explainerModel: string | null; quizModel: string | null } {
  const cfg = vscode.workspace.getConfiguration("explain");
  const model = (key: string) => {
    const value = cfg.get<string>(key) || "default";
    return value === "default" ? null : value;
  };
  return {
    command: cfg.get<string>("claudePath") || "claude",
    coderModel: model("coderModel"),
    explainerModel: model("explainerModel"),
    // The session that prepares the quiz questions ahead of time; "default" means the explainer's model.
    quizModel: model("quizModel") ?? model("explainerModel"),
  };
}

export type You = { profile: string; about: string; detail: string; familiarity: string; walkthrough: boolean; fullInChat: boolean; summaryStyle: "bullets" | "paragraph" };

/** Presets each profile sets detail and familiarity to (the Settings page applies them; "custom" leaves them). */
export const PROFILES: Record<string, { detail: string; familiarity: string; label: string }> = {
  student: { detail: "detailed", familiarity: "new", label: "Student" },
  "domain-scientist": { detail: "detailed", familiarity: "familiar", label: "Domain scientist" },
  "software-engineer": { detail: "brief", familiarity: "expert", label: "Software engineer" },
  custom: { detail: "standard", familiarity: "familiar", label: "Custom" },
};

/** The engineer's explainer preferences (VS Code user settings, the Settings page's "You and the explainer"). */
export function you(): You {
  const cfg = vscode.workspace.getConfiguration("explain");
  return {
    profile: cfg.get<string>("you.profile") || "custom",
    about: cfg.get<string>("you.about") || "",
    detail: cfg.get<string>("explainer.detail") || "standard",
    familiarity: cfg.get<string>("explainer.familiarity") || "familiar",
    walkthrough: cfg.get<boolean>("explainer.walkthrough") ?? true,
    fullInChat: cfg.get<boolean>("explainer.fullInChat") ?? true,
    summaryStyle: cfg.get<string>("explainer.summaryStyle") === "paragraph" ? "paragraph" : "bullets",
  };
}

/** The "About the engineer" block appended to the explain agent's system prompt. */
export function aboutEngineer(prefs: You = you()): string {
  const detail = {
    brief: "Keep explanations and walkthroughs short: the key change, the one place to look, the main risk.",
    standard: "Explain at a normal depth.",
    detailed: "Explain in detail: spell out the reasoning, define terms, and show the before and after.",
  }[prefs.detail] ?? "";
  const familiarity = {
    new: "They are new to this codebase: say where things live and how the parts connect before the details.",
    familiar: "They know this codebase reasonably well.",
    expert: "They know this codebase well: skip what an expert would know and go straight to what changed.",
  }[prefs.familiarity] ?? "";
  const who = prefs.profile !== "custom" ? `The engineer describes themselves as a ${PROFILES[prefs.profile]?.label.toLowerCase()}. ` : "";
  const about = prefs.about.trim() ? ` In their words: ${prefs.about.trim()}` : "";
  return `About the engineer you are explaining to. ${who}${familiarity} ${detail}${about}`.trim();
}

/** How to install what is missing on this machine, or undefined when there is no one-line way. */
async function installCommand(name: string): Promise<string | undefined> {
  const mac = process.platform === "darwin";
  const win = process.platform === "win32";
  const brew = mac && !!(await version("brew", ["--version"]));
  if (name === "Python 3.10+") {
    // No Homebrew on a Mac: open python.org's installer page (the engineer runs the installer, then reloads).
    return brew ? "brew install python" : mac ? "open https://www.python.org/downloads/macos/"
      : win ? "winget install -e --id Python.Python.3.12" : undefined;
  }
  if (name === "git") {
    return brew ? "brew install git" : mac ? "xcode-select --install" : win ? "winget install -e --id Git.Git" : undefined;
  }
  if (name === "Claude Code") {
    // npm when it is there (that is how most people have it), else Anthropic's native installer; then sign in once.
    if (await version("npm", ["--version"])) {
      return "npm install -g @anthropic-ai/claude-code && claude auth login";
    }
    return win ? "irm https://claude.ai/install.ps1 | iex" : "curl -fsSL https://claude.ai/install.sh | bash && claude auth login";
  }
  if (name === "Claude Code sign-in") {
    return `${agent().command} auth login`;
  }
  return undefined;
}

/** Python 3.10+, git and Claude Code (signed in): what this machine needs. Whether the open folder is a repository
 * is the sidebar's job (its "Open a folder" and "not a git repository" screens), not a missing requirement. */
export async function check(): Promise<Requirement[]> {
  const out: Requirement[] = [];
  // Bundled core, else explain.pythonPath, else (a dev checkout, `explain` from PATH) the first Python 3.10+ on PATH.
  const python = core?.python ?? (vscode.workspace.getConfiguration("explain").get<string>("pythonPath") || await findPython());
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
  if (claudeVersion) {
    // `claude auth status` prints {"loggedIn": …}; an older Claude Code without it is taken as signed in.
    const auth = await output(command, ["auth", "status"]);
    let signedIn = true;
    try {
      signedIn = JSON.parse(auth ?? "{}").loggedIn !== false;
    } catch { /* not JSON: an older version */ }
    out.push({ name: "Claude Code sign-in", ok: signedIn, detail: signedIn ? "signed in" : "not signed in", action: "Sign in",
      fix: "Sign in to Claude Code once: the coder and the explainer run on your own account." });
  }
  for (const r of out) {
    if (!r.ok) {
      r.install = await installCommand(r.name);
    }
  }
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

/** The first Python 3.10+ found: python, python3, the versioned names Homebrew and python.org install (macOS's own
 * python3 is 3.9), then the Windows launcher. */
async function findPython(): Promise<string | null> {
  const candidates: [string, string[]][] = ["python", "python3", "python3.13", "python3.12", "python3.11", "python3.10"]
    .map((cmd) => [cmd, []]);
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
