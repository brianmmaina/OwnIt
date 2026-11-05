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
