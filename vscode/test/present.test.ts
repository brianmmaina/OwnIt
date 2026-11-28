import assert from "node:assert/strict";
import { test } from "node:test";
import type { Row, Status } from "../src/cli";
import { allowRule, briefOf, forDisplay, isQuizAnswer, tagMessages, timeline } from "../src/present";

const row = (commit: string, step: number, verdict: Row["verdict"], extra: Partial<Row> = {}): Row =>
  ({ commit, step, resolves: null, subject: `step ${step}`, explained: true, verdict, quiz: null, ...extra });

const status = (over: Partial<Status>): Status => ({
  feature: "tags", target: "main", refs: { a: "a", b: "b" }, pending: [], history: [], open: [], rejected: [],
  resolved: [], done: false, interview: null, coder: null,
  progress: { total: 3, on_b: 0, working_on: null, skipped: [] }, window: { unreviewed: 0, ahead: 0, max: 2 }, ...over,
});

test("the timeline lists approvals, patches, pending commits, steers and the interview in order", () => {
  const events = timeline(status({
    history: [row("c0", 0, "approve", { quiz: "pass" }), row("c1", 1, "patch"), row("c2", 2, null)],
    open: [{ id: "S1", kind: "patch", step: 1, sha: "c1", by: "me", note: "split on commas", resolved_by: null },
      { id: "S2", kind: "steer", step: null, sha: null, by: "me", note: "keep it small", resolved_by: null }],
    interview: { assessment: "pass", b: "b", t: "t", summary: "", current: true, attested: null },
  }));
  assert.deepEqual(events.map((e) => e.kind), ["approve", "patch", "pending", "steer", "interview"]);
  assert.match(events[0].text, /#0 step 0: approved, pre-flight check passed/);
  assert.match(events[1].text, /patched S1 "split on commas", fix pending/);
  assert.equal(events[4].text, "Signoff interview: pass");
});

test("a reject shows where its redo came, or as pending until then", () => {
  const rejected = [{ id: "S3", kind: "reject" as const, step: 2, sha: "c2", by: "me", note: "use the helper",
    reason: "approach", resolved_by: null, dropped: [{ commit: "c2", step: 2, subject: "step 2" }] }];
  assert.match(timeline(status({ rejected }))[0].text, /#2 rejected \(approach\): use the helper; redo pending/);
  const redone = timeline(status({ rejected, history: [row("c2b", 2, "approve", { resolves: "S3" })] }));
  assert.deepEqual(redone.map((e) => e.kind), ["reject", "fix"]);
  assert.match(redone[0].text, /dropped #2/);
});

test("messages are tagged with the commit they follow and whether they are part of a quiz", () => {
  const tagged = tagMessages([
    { role: "explainer", text: "Here is c1.", commit: "c1" } as any,
    { role: "explainer", text: "```truefalse\nload() returns []\n```" } as any,
    { role: "you", text: "True" } as any,
  ]);
  assert.deepEqual(tagged.map((m) => [m.about, m.quiz]), [["c1", false], ["c1", true], ["c1", true]]);
});

test("a plan block becomes a card and a spec block a quote", () => {
  assert.equal(forDisplay("```plan\n## #0 a\n## #1 b\n```"), "```plan-saved\nSteps: 2\n```");
  assert.match(forDisplay("```spec\nTags for notes\n```"), /^> \*\*Your summary · saved as the spec\*\*\n>\n> Tags for notes/);
});

test("the brief is the opening paragraph, one bullet per sentence unless a paragraph is asked for", () => {
  const text = "Adds tags. Old notes still load.\n\n## What could break\n- nothing";
  assert.equal(briefOf(text), "- Adds tags.\n- Old notes still load.");
  assert.equal(briefOf(text, "paragraph"), "Adds tags. Old notes still load.");
  assert.equal(briefOf("- already\n- a list"), "- already\n- a list");
});

test("allow rules cover plain commands and refuse chains", () => {
  assert.equal(allowRule("Bash", "python -m pytest -q tests"), "Bash(python -m pytest:*)");
  assert.equal(allowRule("Bash", "npm test"), "Bash(npm test:*)");
  assert.equal(allowRule("Bash", "ls -la"), "Bash(ls:*)");
  assert.equal(allowRule("Bash", "cd x && rm -rf y"), null);
  assert.equal(allowRule("Edit", null), "Edit");
  assert.equal(allowRule(null, "ls"), null);
});

test("a quiz answer is True, False, a choice letter or I don't know; anything else is a message", () => {
  for (const answer of ["True", "false\nConfidence: sure", "A) Nothing; your setup commit exists only locally.\nConfidence: fairly sure",
    "C", "I don't know.", "I don't know"]) {
    assert.ok(isQuizAnswer(answer), answer);
  }
  for (const message of ["Ready to sign off.", "Also, why does it push?", "A question about Q2", "Truly odd"]) {
    assert.ok(!isQuizAnswer(message), message);
  }
});
