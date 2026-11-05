// Copies the VSIX that `npm run package` built into this folder as explain-vscode.vsix, the file install.js
// installs, then packs the installer into explain-vscode-<version>.tgz: the one file testers get, run with
// `npx ./explain-vscode-<version>.tgz`. Run by `npm run package:npm` in vscode/. The package is private (never on
// npm: it would publish the whole core). The versions of the two packages must match.
const { execSync } = require("child_process");
const fs = require("fs");
const path = require("path");

const here = __dirname;
const ext = JSON.parse(fs.readFileSync(path.join(here, "..", "vscode", "package.json"), "utf8"));
const own = JSON.parse(fs.readFileSync(path.join(here, "package.json"), "utf8"));
if (ext.version !== own.version) {
  console.error(`installer/package.json is ${own.version} but the extension is ${ext.version}: make them match.`);
  process.exit(1);
}
const vsix = path.join(here, "..", "vscode", `${ext.name}-${ext.version}.vsix`);
fs.copyFileSync(vsix, path.join(here, "explain-vscode.vsix"));
const tgz = execSync("npm pack --silent", { cwd: here, encoding: "utf8" }).trim().split("\n").pop();
console.log(`built installer/${tgz}: send it to testers; they run npx ./${tgz}`);
