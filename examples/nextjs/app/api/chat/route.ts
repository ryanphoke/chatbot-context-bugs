import { createOpenAI } from "@ai-sdk/openai";
import { generateText, isStepCount, type ModelMessage } from "ai";
import { activeBugs } from "@/lib/bugs";
import { buildInstructions, maxHistoryMessages, selectWindow } from "@/lib/context";
import { appendMessages, loadMessages } from "@/lib/db";
import { newWorkingMemory, readFacts } from "@/lib/facts";
import { getOrder } from "@/lib/tools";

export const runtime = "nodejs";

// Reads OPENAI_API_KEY and OPENAI_BASE_URL from the environment. Tests point
// OPENAI_BASE_URL at the fake model server (fake_llm/ in the repo root).
const openai = createOpenAI();

export async function POST(request: Request) {
  const body = await request.json().catch(() => null);
  const { session_id, user_id, message } = body ?? {};
  if (![session_id, user_id, message].every((v) => typeof v === "string" && v.length > 0)) {
    return Response.json({ error: "session_id, user_id and message are required strings" }, { status: 400 });
  }

  const bugs = activeBugs();
  const userMessage: ModelMessage = { role: "user", content: message };
  const window = selectWindow([...loadMessages(session_id), userMessage], maxHistoryMessages(), bugs);

  const memory = newWorkingMemory(bugs);
  Object.assign(memory.facts, readFacts(user_id, bugs));

  try {
    const result = await generateText({
      model: openai.chat(process.env.CHAT_MODEL ?? "gpt-5-mini"),
      instructions: buildInstructions(memory.facts),
      messages: window,
      tools: { get_order: getOrder },
      stopWhen: isStepCount(5),
    });
    // Saved only after the model answers, so a failed turn leaves no half-written exchange.
    appendMessages(session_id, user_id, [userMessage, ...result.responseMessages]);
    return Response.json({ reply: result.text });
  } catch (error) {
    console.error("chat turn failed:", error);
    return Response.json({ error: "The assistant could not answer. Please try again." }, { status: 502 });
  }
}
