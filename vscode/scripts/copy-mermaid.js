// Copies mermaid's browser build next to the chat page (media/), where the webview loads it. The Explainer chat
// renders ```mermaid blocks with it; nothing else loads it. Re-run by `npm run compile`.
const fs = require("fs");
const path = require("path");

const from = require.resolve("mermaid/dist/mermaid.min.js");
const to = path.join(__dirname, "..", "media", "mermaid.min.js");
if (!fs.existsSync(to) || fs.statSync(to).mtimeMs < fs.statSync(from).mtimeMs) {
  fs.copyFileSync(from, to);
}
