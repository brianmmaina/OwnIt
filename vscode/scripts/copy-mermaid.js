// Copies mermaid's browser build next to the chat page (media/), where the webview loads it. The Explainer chat
// renders ```mermaid blocks with it; nothing else loads it. Re-run by `npm run compile`.
const fs = require("fs");
const path = require("path");

// Pele's browser build (sets the global `pele`) goes there too, for the flowchart viewer.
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
