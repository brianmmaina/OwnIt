import assert from "node:assert/strict";
import { test } from "node:test";
import { DEFAULT_QUESTION, highlightPrompt, readResult } from "../src/ask";

test("a highlight's prompt carries where, the code and the question", () => {
  const prompt = highlightPrompt({ where: "src/store.py:40-42", code: "def load():\n    return {}\n\n", question: "Why a dict?" });
  assert.match(prompt, /highlighted src\/store\.py:40-42 and asks: Why a dict\?/);
  assert.match(prompt, /```\ndef load\(\):\n    return \{\}\n```/);
  assert.ok(!prompt.includes("pre-flight"));
});

test("Explain this asks the default question, and code with fences gets a longer fence", () => {
  const prompt = highlightPrompt({ where: "README.md:3", code: "```bash\nls\n```" });
  assert.ok(prompt.includes(DEFAULT_QUESTION));
  assert.match(prompt, /````\n```bash\nls\n```\n````/);
});

test("during a pre-flight check the open question is passed on and must not be answered", () => {
  const prompt = highlightPrompt({ where: "a.py:1", code: "x = 1", quiz: "True or false: load() returns []" });
  assert.ok(prompt.includes("True or false: load() returns []"));
  assert.match(prompt, /never say or hint whether that statement is true or false/);
});

test("the result is the answer and the session, or a readable error", () => {
  assert.deepEqual(readResult('{"type":"result","result":" It loads. ","session_id":"s1","is_error":false}\n'),
    { text: "It loads.", session: "s1" });
  assert.equal(readResult('{"type":"result","subtype":"error_max_turns","is_error":true,"session_id":"s2"}').error,
    "The explainer stopped (error_max_turns).");
  assert.equal(readResult("").error, "No answer came back.");
  assert.match(readResult("not json").error!, /^Unexpected output/);
});
