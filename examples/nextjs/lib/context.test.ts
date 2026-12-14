import type { ModelMessage } from "ai";
import { describe, expect, it } from "vitest";
import { activeBugs } from "./bugs";
import { buildInstructions, selectWindow } from "./context";

const user = (text: string): ModelMessage => ({ role: "user", content: text });
const assistant = (text: string): ModelMessage => ({ role: "assistant", content: text });
const toolCall: ModelMessage = {
  role: "assistant",
  content: [{ type: "tool-call", toolCallId: "call_1", toolName: "get_order", input: { order_id: "4417" } }],
};
const toolResult: ModelMessage = {
  role: "tool",
  content: [
    { type: "tool-result", toolCallId: "call_1", toolName: "get_order", output: { type: "json", value: {} } },
  ],
};

// user, tool call, tool result, answer, user, answer, new question
const conversation = [
  user("look up order 4417"),
  toolCall,
  toolResult,
  assistant("It shipped."),
  user("Thanks"),
  assistant("Anytime"),
  user("When will it arrive?"),
];

describe("selectWindow (fixed)", () => {
  const fixed = activeBugs("");

  it("keeps the newest messages, including the question just asked", () => {
    const window = selectWindow(conversation, 3, fixed);
    expect(window.at(-1)).toEqual(user("When will it arrive?"));
  });

  it("never starts on a tool result", () => {
    // The 5 newest messages start with the tool result; the window must skip past it.
    const window = selectWindow(conversation, 5, fixed);
    expect(window[0].role).toBe("user");
    expect(window).toEqual(conversation.slice(4));
  });
});

describe("selectWindow (bugs on)", () => {
  it("trim_newest drops the question just asked", () => {
    const window = selectWindow(conversation, 3, activeBugs("trim_newest"));
    expect(window).not.toContainEqual(user("When will it arrive?"));
  });

  it("split_tool_pair starts the window on an orphaned tool result", () => {
    const window = selectWindow(conversation, 5, activeBugs("split_tool_pair"));
    expect(window[0].role).toBe("tool");
  });
});

describe("activeBugs and instructions", () => {
  it("rejects unknown bug names", () => {
    expect(() => activeBugs("not_a_bug")).toThrow(/Unknown bug mode/);
  });

  it("lists the user's facts in the instructions", () => {
    expect(buildInstructions({ name: "Alice" })).toContain("- name: Alice");
  });
});
