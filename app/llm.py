"""Claude API client. Tests replace this with a fake (tests/fakes.py)."""

from __future__ import annotations

from typing import Any, cast

import anthropic
from anthropic.types.beta import BetaMessageParam, BetaToolParam

from .context import LLMTurn
from .store import Message

MODEL = "claude-opus-5-5"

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


def _block_to_dict(block: Any) -> dict:
    # SDK content blocks are models; turning them into plain dicts lets the app
    # (and the test fake) handle one shape. They are sent back unchanged.
    return block.to_dict()


class AnthropicLLM:
    def __init__(self, model: str = MODEL, client: anthropic.AsyncAnthropic | None = None):
        self.model = model
        # Credentials resolve from the environment: ANTHROPIC_API_KEY, or a
        # profile created with `ant auth login`.
        self.client = client or anthropic.AsyncAnthropic()

    async def _create(self, system: str, messages: list[dict], max_tokens: int, tools: list[dict]) -> Any:
        try:
            response = await self.client.beta.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                # The app keeps messages and tools as plain dicts in the API's shape.
                messages=cast(list[BetaMessageParam], messages),
                tools=cast(list[BetaToolParam], tools) if tools else anthropic.omit,
                # Chat turns and summaries don't need deep reasoning.
                output_config={"effort": "low"},
                # If a safety classifier declines, the API retries on a fallback model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except TypeError as exc:
            if "authentication" in str(exc):
                raise ClaudeNotConfigured(
                    "No Claude credentials found. Run `ant auth login` or set ANTHROPIC_API_KEY."
                ) from exc
            raise
        if response.stop_reason == "refusal":
            raise ClaudeRefusal("Claude declined to answer this request.")
        return response

    async def reply(self, system: str, messages: list[dict], tools: list[dict]) -> LLMTurn:
        response = await self._create(system, messages, 16000, tools)
        # Keep every block, thinking included: within one turn's tool loop the
        # assistant content must go back to the API exactly as it came.
        return LLMTurn([_block_to_dict(b) for b in response.content], response.stop_reason)

    async def summarize(self, previous_summary: str, messages: list[Message]) -> str:
        transcript = "\n".join(f"{m.role.upper()}: {m.content}" for m in messages)
        prompt = (
            f"<existing_summary>\n{previous_summary or '(empty)'}\n</existing_summary>\n\n"
            f"<new_messages>\n{transcript}\n</new_messages>"
        )
        response = await self._create(SUMMARY_INSTRUCTIONS, [{"role": "user", "content": prompt}], 4000, [])
        return "".join(block.text for block in response.content if block.type == "text").strip()
