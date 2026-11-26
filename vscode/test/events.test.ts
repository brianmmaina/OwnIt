import assert from "node:assert/strict";
import { test } from "node:test";
import { describeProgress, hideQuizAnswers, newProgress, parseEvent, trackProgress } from "../src/events";

test("init carries the session id", () => {
  assert.deepEqual(parseEvent({ type: "system", subtype: "init", session_id: "s1" }), { messages: [], session: "s1" });
});

test("assistant text and tool calls become chat lines", () => {
  const { messages } = parseEvent({
    type: "assistant",
    message: { content: [
      { type: "thinking" },
      { type: "text", text: "Explained #2." },
      { type: "tool_use", name: "Bash", input: { command: "explain status --json\nmore" } },
      { type: "tool_use", name: "Read", input: { file_path: "notes/query.py" } },
    ] },
  });
  assert.deepEqual(messages, [
    { role: "explainer", text: "Explained #2." },
    { role: "tool", text: "$ explain status --json" },
    { role: "tool", text: "read notes/query.py" },
  ]);
});

test("failed tool results and denials are shown, the turn's result is returned", () => {
  assert.deepEqual(parseEvent({ type: "user", message: { content: [{ type: "tool_result", is_error: true, content: "boom\nstack" }] } }).messages,
    [{ role: "tool", text: "failed: boom" }]);
  const blocked = "Permission to use Bash has been denied because Claude Code is running in don't ask mode.";
  assert.deepEqual(parseEvent({ type: "user", message: { content: [{ type: "tool_result", is_error: true, content: blocked }] } }).messages,
    [{ role: "tool", text: "blocked: not on the explainer's allow list" }]);
  const end = parseEvent({ type: "result", is_error: false, result: "done", session_id: "s1",
    permission_denials: [{ tool_name: "Bash", tool_input: { command: "rm -rf x" } }] });
  assert.equal(end.result, "done");
  assert.deepEqual(end.messages, []);
});

test("partial text arrives as deltas; other stream events are ignored", () => {
  const delta = { type: "stream_event", event: { type: "content_block_delta", delta: { type: "text_delta", text: "Expl" } } };
  assert.deepEqual(parseEvent(delta), { messages: [], delta: "Expl" });
  assert.deepEqual(parseEvent({ type: "stream_event", event: { type: "message_start" } }), { messages: [] });
});

test("the status line follows what the turn is doing", () => {
  const p = newProgress();
  assert.equal(describeProgress(p, false, "Thinking…"), "Thinking…");
  const use = (name: string, input: object) => trackProgress(p, { type: "assistant", message: { content: [{ type: "tool_use", name, input }] } });
  use("Grep", { pattern: "hook" });
  assert.equal(describeProgress(p, false, "x"), "Searching the code…");
  use("Read", { file_path: "c:\\repo\\src\\explain\\hook.py" });
  use("Read", { file_path: "/repo/vscode/src/core.ts" });
  assert.equal(describeProgress(p, false, "x"), "Reading the code (2 files so far, last: core.ts)…");
  use("Bash", { command: "explain plan save --feature f --json <<'PLAN'\n# Plan" });
  assert.equal(describeProgress(p, false, "x"), "Saving the plan…");
  use("Bash", { command: "git log --oneline -5" });
  assert.equal(describeProgress(p, false, "x"), "Running git log --oneline…");
  assert.equal(describeProgress(p, true, "x"), "Writing…");
});

test("quiz answers are hidden while the reply streams in", () => {
  const block = "```truefalse\nScope: function\nTrue: load() fills tags with [].\nFalse: load() leaves tags None.\n```";
  const done = hideQuizAnswers(`Five questions.\n\n${block}\n\n${block}\n\nAfter.`);
  assert.equal(done, "Five questions.\n\n*Writing question 1…*\n\n*Writing question 2…*\n\nAfter.");
  const open = hideQuizAnswers("Two questions.\n\n```truefalse\nScope: file\nTrue: half writt");
  assert.equal(open, "Two questions.\n\n*Writing question 1…*");
  assert.ok(!hideQuizAnswers(`${block}\n\`\`\`truefalse\nTrue: x`).includes("True:"));
  assert.equal(hideQuizAnswers("```python\nprint(1)\n```"), "```python\nprint(1)\n```");
});
