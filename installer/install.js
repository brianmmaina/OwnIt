#!/usr/bin/env node
// node installer/install.js, run from a clone of this repository: builds the extension from the source on disk
// (`npm ci` then `npm run package` in vscode/) and installs that VSIX into VS Code, VS Code Insiders (--insiders) or
// Cursor (--cursor) with their `--install-extension` CLI. What gets installed is the code in this clone, so people (or
// their agent) can read it first. --no-build installs the VSIX the last build left. Plain Node, no dependencies.
// Before installing it warns about what Explain needs at run time; the extension's first-run screen sets those up.
"use strict";

const { spawnSync } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");

const VSCODE_DIR = path.join(__dirname, "..", "vscode");
const WIN = process.platform === "win32";

const EDITORS = {
  code: {
    label: "VS Code",
    mac: "/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code",
    win: "Microsoft VS Code\\bin\\code.cmd",
    help: "In VS Code, open the Command Palette (Cmd/Ctrl+Shift+P) and run \"Shell Command: Install 'code' command in PATH\".",
  },
  "code-insiders": {
    label: "VS Code Insiders",
    mac: "/Applications/Visual Studio Code - Insiders.app/Contents/Resources/app/bin/code-insiders",
    win: "Microsoft VS Code Insiders\\bin\\code-insiders.cmd",
    help: "In VS Code Insiders, run \"Shell Command: Install 'code-insiders' command in PATH\" from the Command Palette.",
  },
  cursor: {
    label: "Cursor",
    mac: "/Applications/Cursor.app/Contents/Resources/app/bin/cursor",
    win: "cursor\\resources\\app\\bin\\cursor.cmd",
    help: "In Cursor, run \"Shell Command: Install 'cursor' command in PATH\" from the Command Palette.",
  },
};

/** Runs a command; its output (stdout, else stderr) trimmed, or null when it fails or does not exist. */
function output(cmd, args) {
  // .cmd shims (npm's claude, VS Code's code.cmd) only run through a shell on Windows.
  const shell = WIN && !/\.exe$/i.test(cmd);
  const quoted = shell ? args.map((a) => (/\s/.test(a) ? `"${a}"` : a)) : args;
  const res = spawnSync(shell && /\s/.test(cmd) ? `"${cmd}"` : cmd, quoted, { encoding: "utf8", timeout: 15000, shell });
  if (res.error || res.status !== 0) return null;
  return (res.stdout || "").trim() || (res.stderr || "").trim();
}

/** `name` on PATH (with Windows' executable extensions), or null. */
function onPath(name) {
  const exts = WIN ? (process.env.PATHEXT || ".EXE;.CMD;.BAT").split(";") : [""];
  for (const dir of (process.env.PATH || "").split(path.delimiter)) {
    for (const ext of exts) {
      const file = path.join(dir, name + ext.toLowerCase());
      if (dir && fs.existsSync(file)) return file;
    }
  }
  return null;
}

/** The editor's CLI: PATH first, then where its installer puts it. */
function findEditor(name) {
  const editor = EDITORS[name];
  const found = onPath(name);
  if (found) return found;
  const places = [];
  if (process.platform === "darwin") places.push(editor.mac, path.join(os.homedir(), editor.mac));
  if (WIN && process.env.LOCALAPPDATA) places.push(path.join(process.env.LOCALAPPDATA, "Programs", editor.win));
  return places.find((p) => fs.existsSync(p)) || null;
}

/** What Explain needs at run time that this machine lacks (warnings only). */
function missing() {
  const out = [];
  const py = ["python3", "python3.13", "python3.12", "python3.11", "python3.10", "python", ...(WIN ? ["py"] : [])]
    .some((cmd) => output(cmd, [...(cmd === "py" ? ["-3"] : []), "-c", "import sys; print(sys.version_info >= (3, 10))"]) === "True");
  if (!py) out.push("Python 3.10 or newer (macOS's built-in python3 is 3.9)");
  if (!output("git", ["--version"])) out.push("git");
  if (!output("claude", ["--version"])) out.push("Claude Code (the claude command; sign in once with `claude`)");
  return out;
}

/** The VSIX `npm run package` writes for the extension's current version. */
function vsixPath() {
  const ext = JSON.parse(fs.readFileSync(path.join(VSCODE_DIR, "package.json"), "utf8"));
  return path.join(VSCODE_DIR, `${ext.name}-${ext.version}.vsix`);
}

/** Runs npm in vscode/ with its output shown; true when it succeeds. */
function npm(args) {
  console.log(`\n> npm ${args.join(" ")}   (in vscode/)`);
  const res = spawnSync(WIN ? "npm.cmd" : "npm", args, { cwd: VSCODE_DIR, stdio: "inherit", shell: WIN });
  return !res.error && res.status === 0;
}

/** Builds the VSIX from this clone: the dependencies pinned by package-lock.json, then the extension and its bundled core. */
function build() {
  if (!output(WIN ? "npm.cmd" : "npm", ["--version"])) {
    console.error("explain-vscode: building needs npm (it comes with Node.js).");
    return false;
  }
  console.log("Building Explain from the source in this folder…");
  if (!npm(["ci"]) || !npm(["run", "package"])) {
    console.error("\nThe build failed; see the output above.");
    return false;
  }
  return true;
}

function main(argv) {
  if (argv.includes("--help") || argv.includes("-h")) {
    console.log("Usage: node installer/install.js [--insiders | --cursor] [--no-build]\n\nBuilds the Explain extension from " +
      "this clone and installs it into VS Code (or VS Code Insiders, or Cursor).\n--no-build installs the VSIX the last " +
      "build left instead of building again.");
    return 0;
  }
  const name = argv.includes("--cursor") ? "cursor" : argv.includes("--insiders") ? "code-insiders" : "code";
  const editor = EDITORS[name];
  if (!fs.existsSync(path.join(VSCODE_DIR, "package.json"))) {
    console.error("explain-vscode: run this from a clone of the explain repository (vscode/ is missing).");
    return 1;
  }
  const gaps = missing();
  if (gaps.length) {
    console.warn(`Note: Explain will also need ${gaps.join(", ")}. Its first-run screen in ${editor.label} ` +
      "offers to set these up.\n");
  }
  const cli = findEditor(name);
  if (!cli) {
    console.error(`Could not find the \`${name}\` command for ${editor.label}.\n${editor.help}\nThen run this again.`);
    return 1;
  }
  if (!argv.includes("--no-build") && !build()) return 1;
  const VSIX = vsixPath();
  if (!fs.existsSync(VSIX)) {
    console.error(`explain-vscode: no built extension at ${VSIX}. Run this again without --no-build.`);
    return 1;
  }
  console.log(`\nInstalling Explain into ${editor.label} (${cli})…`);
  const shell = WIN && /\.cmd$/i.test(cli);
  const res = spawnSync(shell ? `"${cli}"` : cli, ["--install-extension", shell ? `"${VSIX}"` : VSIX, "--force"],
    { stdio: "inherit", shell });
  if (res.error || res.status !== 0) {
    console.error(`\nThe install failed${res.error ? `: ${res.error.message}` : ` (exit ${res.status})`}. ` +
      `You can also install the file by hand: Extensions view → … → Install from VSIX… → ${VSIX}`);
    return 1;
  }
  console.log(`\nInstalled. Reload ${editor.label} and click the Explain icon.`);
  return 0;
}

process.exitCode = main(process.argv.slice(2));
