// Reading the explainer's stream-json events. No vscode import, so `npm test` can run it under plain node.

// quiet: background work (explaining queued commits), hidden unless the engineer asks to see activity.
// commit: set on a commit's divider and explanation, so the panel can scroll back to it.
export type Message = { role: "you" | "explainer" | "tool" | "info" | "error"; text: string; quiet?: boolean; commit?: string };

/** Turns one stream-json event into chat messages; returns the turn's result text when the turn ends.
 * delta: text the explainer is still writing (--include-partial-messages), shown live until its message arrives. */
export function parseEvent(event: any): { messages: Message[]; result?: string; session?: string; delta?: string } {
  const messages: Message[] = [];
  if (event.type === "system" && event.subtype === "init") {
    return { messages, session: event.session_id };
  }
  if (event.type === "stream_event") {
    const delta = event.event?.type === "content_block_delta" && event.event.delta?.type === "text_delta" ? event.event.delta.text : undefined;
    return typeof delta === "string" ? { messages, delta } : { messages };
  }
  if (event.type === "assistant") {
    for (const block of event.message?.content ?? []) {
      if (block.type === "text" && block.text.trim()) {
        messages.push({ role: "explainer", text: block.text });
      } else if (block.type === "tool_use") {
        messages.push({ role: "tool", text: describeTool(block.name, block.input ?? {}) });
      }
    }
  } else if (event.type === "user") {
    for (const block of event.message?.content ?? []) {
      if (block?.type === "tool_result" && block.is_error) {
        const text = typeof block.content === "string" ? block.content : JSON.stringify(block.content);
        const denied = /permission|denied|don't ask/i.test(text);
        messages.push({ role: "tool", text: denied ? "blocked: not on the explainer's allow list" : `failed: ${text.split("\n")[0].slice(0, 120)}` });
      }
    }
  } else if (event.type === "result") {
    if (event.is_error) {
      messages.push({ role: "error", text: String(event.result ?? event.subtype ?? "the explainer failed") });
    }
    return { messages, result: typeof event.result === "string" ? event.result : "", session: event.session_id };
  }
  return { messages };
}

function describeTool(name: string, input: any): string {
  if (name === "Bash") {
    return `$ ${String(input.command ?? "").split("\n")[0].slice(0, 120)}`;
  }
  if (name === "Read") {
    return `read ${input.file_path ?? ""}`;
  }
  if (name === "Grep" || name === "Glob") {
    return `${name.toLowerCase()} ${input.pattern ?? ""}`;
  }
  return name;
}

/** What an agent's turn has done so far, for the status line: how many files it read, and its last step. */
export type Progress = { reads: number; file: string; step: string };

export function newProgress(): Progress {
  return { reads: 0, file: "", step: "" };
}

/** Folds one stream-json event into the turn's progress (tool calls only; text is tracked as the draft). */
export function trackProgress(progress: Progress, event: any): void {
  if (event?.type !== "assistant") {
    return;
  }
  for (const block of event.message?.content ?? []) {
    if (block?.type !== "tool_use") {
      continue;
    }
    const input = block.input ?? {};
    if (block.name === "Read") {
      progress.reads += 1;
      progress.file = String(input.file_path ?? "").split(/[\\/]/).pop() ?? "";
      progress.step = "read";
    } else if (block.name === "Grep" || block.name === "Glob") {
      progress.step = "search";
    } else if (block.name === "Bash") {
      progress.step = `$${String(input.command ?? "").split("\n")[0]}`;
    } else {
      progress.step = String(block.name ?? "");
    }
  }
}

/** The status line for a turn in progress: "Reading the code (12 files so far, last: core.ts)…", "Saving the plan…". */
export function describeProgress(progress: Progress, writing: boolean, fallback: string): string {
  if (writing) {
    return "Writing…";
  }
  const step = progress.step;
  if (step.startsWith("$")) {
    const command = step.slice(1).trim();
    if (/^explain\s+spec\b/.test(command)) return "Saving your summary…";
    if (/^explain\s+plan\s+(save|check)\b/.test(command)) return "Saving the plan…";
    if (/^explain\s+test\b/.test(command)) return "Running the tests…";
    if (/^explain\s+quiz\b/.test(command)) return "Recording your answer…";
    if (/^explain\s+explanation\b/.test(command)) return "Saving the explanation…";
    return `Running ${command.split(/\s+/).slice(0, 3).join(" ")}…`;
  }
  if (step === "read" || step === "search") {
    const files = progress.reads === 1 ? "1 file" : `${progress.reads} files`;
    return progress.reads ? `Reading the code (${files} so far, last: ${progress.file})…` : "Searching the code…";
  }
  return fallback;
}

/** The explainer's reply as it streams in, with every ```truefalse block (finished or still being written) replaced by
 * a placeholder. A block holds both versions of a statement, labelled True: and False:, and the chat only turns it
 * into a question card once the message is complete: shown raw while streaming, it would give the answers away. */
export function hideQuizAnswers(text: string): string {
  let count = 0;
  return text.replace(/```truefalse[^\n]*(?:\n[\s\S]*?(?:\n```|$)|$)/g, () => `*Writing question ${++count}…*`);
}
