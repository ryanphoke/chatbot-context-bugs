"""Claude API client. Tests replace this with a fake (tests/fakes.py)."""

from __future__ import annotations

import anthropic

from .store import Message

SUMMARY_INSTRUCTIONS = (
    "You maintain a running summary of a conversation between a user and an assistant. "
    "Update the existing summary with the new messages. Keep every concrete detail the "
    "user might refer back to later: names, numbers, decisions, preferences, open "
    "questions. Write plain prose, no preamble. Reply with the updated summary only."
)


class ClaudeRefusal(RuntimeError):
    pass


class ClaudeNotConfigured(RuntimeError):
    pass


class AnthropicLLM:
    def __init__(self, model: str = "claude-opus-5-5", client: anthropic.AsyncAnthropic | None = None):
        self.model = model
        # Credentials resolve from the environment: ANTHROPIC_API_KEY, or a
        # profile created with `ant auth login`.
        self.client = client or anthropic.AsyncAnthropic()

    async def _complete(self, system: str, messages: list[dict], max_tokens: int) -> str:
        try:
            return await self._create(system, messages, max_tokens)
        except TypeError as exc:
            if "authentication" in str(exc):
                raise ClaudeNotConfigured(
                    "No Claude credentials found. Run `ant auth login` or set ANTHROPIC_API_KEY."
                ) from exc
            raise

    async def _create(self, system: str, messages: list[dict], max_tokens: int) -> str:
        response = await self.client.beta.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
            # Chat turns and summaries don't need deep reasoning.
            output_config={"effort": "low"},
            # If a safety classifier declines, the API retries on a fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if response.stop_reason == "refusal":
            raise ClaudeRefusal("Claude declined to answer this request.")
        return "".join(block.text for block in response.content if block.type == "text").strip()

    async def reply(self, system: str, messages: list[dict]) -> str:
        return await self._complete(system, messages, max_tokens=16000)

    async def summarize(self, previous_summary: str, messages: list[Message]) -> str:
        transcript = "\n".join(f"{m.role.upper()}: {m.content}" for m in messages)
        prompt = (
            f"<existing_summary>\n{previous_summary or '(empty)'}\n</existing_summary>\n\n"
            f"<new_messages>\n{transcript}\n</new_messages>"
        )
        return await self._complete(SUMMARY_INSTRUCTIONS, [{"role": "user", "content": prompt}], max_tokens=4000)
