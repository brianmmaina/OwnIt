// Copies the Python core (../src/ownit) and the skills (../skills) into the extension, so the VSIX is
// standalone (src/core.ts). install.py finds the skills two levels above itself: core/ownit -> <ext>/skills.
const fs = require("fs");
const path = require("path");

const ext = path.resolve(__dirname, "..");
const repo = path.resolve(ext, "..");
const skip = (src) => !/__pycache__|\.pyc$/.test(src);
const NOTICES = ["LICENSE", "THIRD_PARTY_NOTICES.md"]; // vsce asks for a LICENSE next to package.json
const bundled = [path.join(ext, "core"), path.join(ext, "skills"), ...NOTICES.map((f) => path.join(ext, f))];

// --clean (after vsce): remove the copies, or the dev window (F5) would run this snapshot instead of ../src.
if (process.argv.includes("--clean")) {
  bundled.forEach((p) => fs.rmSync(p, { recursive: true, force: true }));
  process.exit(0);
}

for (const [from, to] of [[path.join(repo, "src", "ownit"), path.join(ext, "core", "ownit")],
                          [path.join(repo, "skills"), path.join(ext, "skills")]]) {
  fs.rmSync(to, { recursive: true, force: true });
  fs.cpSync(from, to, { recursive: true, filter: skip });
  console.log(`bundled ${path.relative(repo, from)} -> ${path.relative(repo, to)}`);
}
NOTICES.forEach((f) => fs.copyFileSync(path.join(repo, f), path.join(ext, f)));
