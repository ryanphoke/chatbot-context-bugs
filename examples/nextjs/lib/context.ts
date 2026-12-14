/**
 * Deciding what the model is sent: which past messages, and which facts.
 * Two of the four bugs live here.
 */

import type { ModelMessage } from "ai";
import type { Bug } from "./bugs";

/**
 * The newest messages that fit in the window, starting on a user message.
 *
 * Starting on a user message matters: a window that starts in the middle of a
 * tool exchange sends a tool result without the call that asked for it, and
 * the API rejects the whole request. Every later message then fails too,
 * because the stored history never changes.
 */
export function selectWindow(history: ModelMessage[], maxMessages: number, bugs: Set<Bug>): ModelMessage[] {
  if (bugs.has("trim_newest")) {
    // BUG trim_newest: keeps the OLDEST messages, so the newest turns (and even
    // the question just asked) fall out once the conversation is long enough.
    return history.slice(0, maxMessages);
  }
  const window = history.slice(-maxMessages);
  if (bugs.has("split_tool_pair")) {
    // BUG split_tool_pair: the cut can land between a tool call and its result.
    return window;
  }
  const firstUser = window.findIndex((m) => m.role === "user");
  return firstUser === -1 ? window : window.slice(firstUser);
}

/**
 * Tool results from earlier turns, replaced with a short note.
 *
 * The answer that used them is still in the history, and the tool can be called
 * again for fresh data. Without this, every lookup stays in the prompt in full
 * on every later turn: costs climb, and in a token-limited window the old tool
 * output pushes out what the user actually said.
 */
export function compactOldToolResults(window: ModelMessage[], bugs: Set<Bug>): ModelMessage[] {
  if (bugs.has("tool_output_bloat")) {
    // BUG tool_output_bloat: old tool output is resent in full on every turn.
    return window;
  }
  return window.map((m) => {
    if (m.role !== "tool") return m;
    return {
      ...m,
      content: m.content.map((part) => {
        if (part.type !== "tool-result") return part;
        const size = JSON.stringify(part.output).length;
        const note = `[Result from an earlier turn, removed to save context (${size} characters). Call ${part.toolName} again if you need its details.]`;
        return { ...part, output: { type: "text" as const, value: note } };
      }),
    };
  });
}

export function buildInstructions(facts: Record<string, string>): string {
  const lines = Object.entries(facts).map(([k, v]) => `- ${k}: ${v}`);
  return [
    "You are the support assistant for an online store. Be brief and friendly.",
    "Use the get_order tool to look up orders.",
    lines.length ? `Known facts about this user:\n${lines.join("\n")}` : "No facts are known about this user yet.",
  ].join("\n\n");
}

export function maxHistoryMessages(): number {
  const n = Number(process.env.MAX_HISTORY_MESSAGES ?? 20);
  if (!Number.isInteger(n) || n < 1) throw new Error("MAX_HISTORY_MESSAGES must be a positive integer");
  return n;
}
