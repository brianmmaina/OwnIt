// What the panel shows, worked out from the core's state and the agents' messages: pure functions with no vscode
// import, so `npm test` runs them under node (test/present.test.ts).
import type { Row, Status } from "./cli";
import type { Message } from "./agent";

export type Event = { kind: "approve" | "patch" | "fix" | "reject" | "pending" | "steer" | "interview"; text: string; sha?: string };

/** Every verdict in order, for the Review view's Timeline: commits as they were reviewed, each reject where its
 * redo came, standing steers, and the interview. */
export function timeline(s: Status): Event[] {
  const entries = [...s.open, ...s.resolved];
  const events: Event[] = [];
  const quiz = (r: Row) => (r.quiz ? `, pre-flight check ${r.quiz === "pass" ? "passed" : "not passed"}` : "");
  for (const row of s.history) {
    const answered = row.resolves ? entries.find((e) => e.id === row.resolves) ?? s.rejected.find((e) => e.id === row.resolves) : undefined;
    if (answered?.kind === "reject") {
      const rej = s.rejected.find((e) => e.id === answered.id);
      const dropped = rej?.dropped?.length ? `; dropped ${rej.dropped.map((d) => `#${d.step}`).join(", ")}` : "";
      events.push({ kind: "reject", text: `#${answered.step} rejected (${answered.reason ?? "no reason"}): ${answered.note}${dropped}` });
    }
    const patch = entries.find((e) => e.kind === "patch" && e.sha && row.commit.startsWith(e.sha));
    const label = `#${row.step} ${row.subject}`;
    if (row.verdict === "patch" && patch) {
      events.push({ kind: "patch", sha: row.commit,
        text: `${label}: patched ${patch.id} "${patch.note}"${patch.resolved_by ? `, fixed by ${patch.resolved_by}` : ", fix pending"}` });
    } else if (row.verdict === "approve" || row.on_b) {
      events.push({ kind: row.resolves ? "fix" : "approve", sha: row.commit,
        text: `${label}: approved${row.resolves ? ` (answers ${row.resolves})` : ""}${quiz(row)}` });
    } else {
      events.push({ kind: "pending", sha: row.commit, text: `${label}: awaiting review` });
    }
  }
  for (const rej of s.rejected.filter((e) => !e.resolved_by && !s.history.some((r) => r.resolves === e.id))) {
    events.push({ kind: "reject", text: `#${rej.step} rejected (${rej.reason ?? "no reason"}): ${rej.note}; redo pending` });
  }
  for (const steer of entries.filter((e) => e.kind === "steer")) {
    events.push({ kind: "steer", text: `Steer ${steer.id}: ${steer.note}` });
  }
  if (s.interview) {
    events.push({ kind: "interview", text: `Signoff interview: ${s.interview.assessment}${s.interview.attested ? `, attested in ${s.interview.attested.slice(0, 7)}` : s.interview.current ? "" : " (out of date)"}` });
  }
  return events;
}

/** Tags each message for the chat's filters: which commit it is about, and whether it belongs to a quiz. */
export function tagMessages(messages: Message[]): (Message & { about?: string; quiz?: boolean })[] {
  let about: string | undefined;
  let inQuiz = false;
  return messages.map((m) => {
    if (m.commit) about = m.commit;
    if (m.role === "explainer" && !m.quiet) inQuiz = /```(truefalse|choice)\b/.test(m.text) || /^\s*A\)\s/m.test(m.text);
    return { ...m, about, quiz: inQuiz && (m.role === "explainer" || m.role === "you") };
  });
}

/** What the chat shows for a message: grill-me's ```spec and ```plan blocks hold markdown that the panel saves; shown
 * as fenced code they would read as raw text, so they are drawn as a quoted card with their markdown rendered. */
export function forDisplay(text: string): string {
  // The plan is read in the sidebar's Plan view, not in the chat: here it is one card with a link to it.
  const steps = (body: string) => (body.match(/^##\s+#\d+/gm) || []).length;
  return text
    .replace(/```plan[^\n]*\n([\s\S]*?)(?:\n```|$)/g, (_all, body: string) => "```plan-saved\nSteps: " + steps(body) + "\n```")
    .replace(/```spec[^\n]*\n([\s\S]*?)(?:\n```|$)/g, (_all, body: string) =>
      "> **Your summary · saved as the spec**\n>\n" + body.split("\n").map((l) => `> ${l}`).join("\n"));
}

/** The explanation's opening paragraph (what changed, before and after): the Review panel's short summary,
 *  as one bullet per sentence unless the user prefers a paragraph. */
export function briefOf(explanation: string, style: "bullets" | "paragraph" = "bullets"): string {
  const blocks = explanation.split(/\n\s*\n/).map((b) => b.trim()).filter((b) => b && !b.startsWith("#") && !b.startsWith("```"));
  const lead = blocks[0] ?? "";
  if (style === "paragraph" || /^\s*([-*]|\d+\.)\s/m.test(lead)) return lead; // already a list: keep it
  const sentences = lead.replace(/\s*\n\s*/g, " ").split(/(?<=[.!?])\s+(?=[A-Z`*(\[])/).map((t) => t.trim()).filter(Boolean);
  return sentences.length > 1 ? sentences.map((t) => `- ${t}`).join("\n") : lead;
}

/** The permission rule that would let the coder run this again without asking, e.g. Bash(python -m pytest:*). */
export function allowRule(tool: string | null, command: string | null): string | null {
  if (!tool) {
    return null;
  }
  if (tool !== "Bash" || !command) {
    return tool;
  }
  // Only plain commands: a loop, a pipe or a chain would turn into a meaningless or far too broad rule.
  if (/[;&|`$<>(){}]/.test(command) || /^\s*(until|while|for|if|do|case|cd|export|source)\b/.test(command)) {
    return null;
  }
  const words = command.trim().split(/\s+/);
  const two = ["python", "python3", "npm", "npx", "uv", "pip", "pip3", "git", "cargo", "go", "make"].includes(words[0]);
  const prefix = words.slice(0, words[0].match(/^python3?$/) && words[1] === "-m" ? 3 : two ? 2 : 1).join(" ");
  return /[()]/.test(prefix) ? null : `Bash(${prefix}:*)`;
}

/** An answer as the quiz card and the box send it: True or False, a multiple-choice letter ("B" or "B) the option's
 * text"), or "I don't know.", on the first line. Anything else sent during a round is held, not answered. */
export function isQuizAnswer(text: string): boolean {
  const first = text.split("\n")[0].trim();
  return /^(true|false)$/i.test(first) || /^[A-F](\)|$)/.test(first) || /^I don't know\.?$/i.test(first);
}
