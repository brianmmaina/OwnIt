// Copies the chat page's browser libraries next to it (media/), where the webview loads them: mermaid renders
// ```mermaid blocks, and Pele (sets the global `pele`) draws flowcharts. Nothing else loads them. Re-run by
// `npm run compile`.
const fs = require("fs");
const path = require("path");

const copies = [
  [require.resolve("mermaid/dist/mermaid.min.js"), "mermaid.min.js"],
  // pele's exports map hides dist/pele.global.js, so find it next to the main entry.
  [path.join(path.dirname(require.resolve("pele")), "pele.global.js"), "pele.global.js"],
];
for (const [from, name] of copies) {
  const to = path.join(__dirname, "..", "media", name);
  if (!fs.existsSync(to) || fs.statSync(to).mtimeMs < fs.statSync(from).mtimeMs) {
    fs.copyFileSync(from, to);
  }
}
