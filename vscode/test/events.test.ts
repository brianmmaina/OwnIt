import assert from "node:assert/strict";
import { test } from "node:test";
import { parseEvent } from "../src/events";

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
