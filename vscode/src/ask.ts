// "Explain this" on highlighted code: the prompt and reading the answer. No vscode import, so `npm test` can run it
// under plain node; selection.ts does the editor side.

export type Highlight = {
  where: string; // "src/notes/store.py:40-44", or with " at commit abc1234" for a commit's version of a file
  code: string;
  question?: string; // none: "Explain this"
  quiz?: string; // the open quiz question, while one is: never answer it for them
};

export const DEFAULT_QUESTION = "What does this code do, and why is it here?";

/** The one-shot prompt for a highlight. The code goes in as text, since a commit's version may not be on disk. */
export function highlightPrompt(h: Highlight): string {
  const fence = h.code.includes("```") ? "````" : "```";
  const lines = [
    `The engineer highlighted ${h.where} and asks: ${h.question?.trim() || DEFAULT_QUESTION}`,
    "",
    fence,
    h.code.replace(/\s+$/, ""),
    fence,
    "",
    "Answer them directly in a few short paragraphs (or a short list), plain words first, citing `path:line` where it " +
      "helps. Read the codebase (Read, Grep, Glob) for whatever context you need: callers, the data it handles, why " +
      "it is written this way. You cannot run commands or edit files. Do not repeat the code back.",
  ];
  if (h.quiz) {
    lines.push(
      "",
      "The engineer is in the middle of a pre-flight check on this code. The open question is:",
      "",
      h.quiz.trim(),
      "",
      "Help them understand the code, but never say or hint whether that statement is true or false, or which option " +
        "is right, and do not state the claim or its opposite as a fact. If their question asks exactly that, say you " +
        "cannot answer it during the pre-flight check and explain the surrounding code instead.",
    );
  }
  return lines.join("\n");
}

/** Claude Code's `--output-format json` result: the answer and the session (for follow-ups), or an error. */
export function readResult(stdout: string): { text: string; session?: string; error?: string } {
  let data: any;
  try {
    data = JSON.parse(stdout.trim().split("\n").pop() || "");
  } catch {
    return { text: "", error: stdout.trim() ? `Unexpected output: ${stdout.trim().slice(0, 200)}` : "No answer came back." };
  }
  const text = typeof data?.result === "string" ? data.result.trim() : "";
  const session = typeof data?.session_id === "string" ? data.session_id : undefined;
  if (data?.is_error || !text) {
    return { text, session, error: text || `The explainer stopped (${data?.subtype ?? "no answer"}).` };
  }
  return { text, session };
}
