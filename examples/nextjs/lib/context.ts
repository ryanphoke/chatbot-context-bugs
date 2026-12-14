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
