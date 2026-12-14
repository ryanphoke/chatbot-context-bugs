import {
  createUIMessageStream,
  createUIMessageStreamResponse,
  isStepCount,
  type ModelMessage,
  streamText,
} from "ai";
import { activeBugs } from "@/lib/bugs";
import { buildInstructions, compactOldToolResults, maxHistoryMessages, selectWindow } from "@/lib/context";
import { appendMessages, claimSession, loadMessages } from "@/lib/db";
import { newWorkingMemory, readFacts } from "@/lib/facts";
import { chatModel } from "@/lib/model";
import { getOrder } from "@/lib/tools";

export const runtime = "nodejs";

/**
 * One chat turn, streamed back as an AI SDK UI message stream (what `useChat` reads).
 *
 * The client sends only the new message. The server owns the conversation: it
 * loads the stored history, decides what the model sees, and saves the turn.
 */
export async function POST(request: Request) {
  const body = await request.json().catch(() => null);
  const { session_id, user_id, message } = body ?? {};
  if (![session_id, user_id, message].every((v) => typeof v === "string" && v.length > 0)) {
    return Response.json({ error: "session_id, user_id and message are required strings" }, { status: 400 });
  }

  const bugs = activeBugs();
  // BUG unbound_session: without this check, anyone who knows (or guesses) a
  // session id can post into it, and the model answers them with the owner's
  // conversation in its context.
  if (!bugs.has("unbound_session") && claimSession(session_id, user_id) !== user_id) {
    return Response.json({ error: "This conversation belongs to another user." }, { status: 403 });
  }

  const userMessage: ModelMessage = { role: "user", content: message };
  const window = compactOldToolResults(
    selectWindow([...loadMessages(session_id), userMessage], maxHistoryMessages(), bugs),
    bugs,
  );

  const memory = newWorkingMemory(bugs);
  Object.assign(memory.facts, readFacts(user_id, bugs));
  const { model, providerOptions } = chatModel();

  const stream = createUIMessageStream({
    execute: async ({ writer }) => {
      const result = streamText({
        model,
        providerOptions,
        instructions: buildInstructions(memory.facts),
        messages: window,
        tools: { get_order: getOrder },
        stopWhen: isStepCount(5),
      });
      writer.merge(
        result.toUIMessageStream({
          onError: reportError,
          // Token usage, for cost dashboards: per model request, and for the whole turn.
          messageMetadata: ({ part }) => {
            if (part.type === "finish-step") return { stepInputTokens: part.usage.inputTokens };
            if (part.type === "finish") {
              return { inputTokens: part.totalUsage.inputTokens, outputTokens: part.totalUsage.outputTokens };
            }
            return undefined;
          },
        }),
      );
      // Save before the stream closes, so the client can't send its next message
      // before this turn is in the database. A turn that failed is not saved,
      // so it can't leave a half-written exchange in the history.
      let finishReason: string;
      try {
        finishReason = await result.finishReason;
      } catch {
        return; // already reported to the client through the merged stream
      }
      if (finishReason !== "error") {
        appendMessages(session_id, user_id, [userMessage, ...(await result.responseMessages)]);
      }
    },
    onError: reportError,
  });
  return createUIMessageStreamResponse({ stream });
}

function reportError(error: unknown): string {
  console.error("chat turn failed:", error);
  return "The assistant could not answer. Please try again.";
}
