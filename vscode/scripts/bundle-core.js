// Copies the Python core (../src/explain) and the skills (../skills) into the extension, so the VSIX is
// standalone (src/core.ts). install.py finds the skills two levels above itself: core/explain -> <ext>/skills.
const fs = require("fs");
const path = require("path");

const ext = path.resolve(__dirname, "..");
const repo = path.resolve(ext, "..");
const skip = (src) => !/__pycache__|\.pyc$/.test(src);
const bundled = [path.join(ext, "core"), path.join(ext, "skills"), path.join(ext, "LICENSE")];

// --clean (after vsce): remove the copies, or the dev window (F5) would run this snapshot instead of ../src.
if (process.argv.includes("--clean")) {
  bundled.forEach((p) => fs.rmSync(p, { recursive: true, force: true }));
  process.exit(0);
}

for (const [from, to] of [[path.join(repo, "src", "explain"), path.join(ext, "core", "explain")],
                          [path.join(repo, "skills"), path.join(ext, "skills")]]) {
  fs.rmSync(to, { recursive: true, force: true });
  fs.cpSync(from, to, { recursive: true, filter: skip });
  console.log(`bundled ${path.relative(repo, from)} -> ${path.relative(repo, to)}`);
}
fs.copyFileSync(path.join(repo, "LICENSE"), path.join(ext, "LICENSE")); // vsce asks for one next to package.json
