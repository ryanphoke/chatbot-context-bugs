/**
 * Which model the chat uses. CHAT_PROVIDER picks the provider:
 *
 * - openai (default): reads OPENAI_API_KEY and OPENAI_BASE_URL
 * - anthropic: reads ANTHROPIC_API_KEY and ANTHROPIC_BASE_URL (include the /v1)
 *
 * Tests point the base URL at the fake model server (fake_llm/ in the repo root),
 * which speaks both APIs.
 */

import { createAnthropic } from "@ai-sdk/anthropic";
import { createOpenAI } from "@ai-sdk/openai";
import type { LanguageModel } from "ai";

type ProviderOptions = Record<string, Record<string, string>>;

export function chatModel(): { model: LanguageModel; providerOptions: ProviderOptions } {
  const provider = process.env.CHAT_PROVIDER ?? "openai";
  if (provider === "anthropic") {
    return {
      model: createAnthropic().messages(process.env.CHAT_MODEL ?? "claude-opus-5-5"),
      // A short support chat needs little thinking. If a safety classifier declines a
      // reply, the API retries it on a fallback model instead of returning a refusal.
      providerOptions: { anthropic: { effort: "low", fallbacks: "default" } },
    };
  }
  if (provider === "openai") {
    return { model: createOpenAI().chat(process.env.CHAT_MODEL ?? "gpt-5-mini"), providerOptions: {} };
  }
  throw new Error(`CHAT_PROVIDER must be "openai" or "anthropic", not "${provider}"`);
}
