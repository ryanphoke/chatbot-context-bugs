"""A stand-in for Claude that records exactly what it was sent.

Every context bug ultimately shows up as "the model was sent the wrong
thing", so the tests assert on these recordings, not on generated text.
Fast, free and deterministic.

Like the real API, it rejects a request whose tool_use / tool_result blocks
don't pair up, with a 400 carrying the same kind of message.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field

import anthropic
import httpx2

from app.context import LLMTurn
from app.store import Message

LOOKUP = re.compile(r"look up order (\d+)", re.IGNORECASE)


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    parts = []
    for b in content:
        if b.get("type") == "text":
            parts.append(b.get("text", ""))
        elif b.get("type") == "tool_use":
            parts.append(json.dumps(b.get("input")))
        elif b.get("type") == "tool_result":
            parts.append(str(b.get("content")))
    return "\n".join(parts)


def _ids(content, block_type: str, key: str) -> list[str]:
    if isinstance(content, str):
        return []
    return [b[key] for b in content if b.get("type") == block_type]


def bad_request(message: str) -> anthropic.BadRequestError:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    body = {"type": "error", "error": {"type": "invalid_request_error", "message": message}}
    return anthropic.BadRequestError(message, response=httpx2.Response(400, request=request), body=body)


def validate(messages: list[dict]) -> None:
    """The structural checks the Messages API applies to tool blocks."""
    if not messages or messages[0]["role"] != "user":
        raise bad_request("messages.0: the first message must use the `user` role")
    for i, m in enumerate(messages):
        for tool_use_id in _ids(m["content"], "tool_result", "tool_use_id"):
            prev = messages[i - 1] if i > 0 else None
            if not prev or prev["role"] != "assistant" or tool_use_id not in _ids(prev["content"], "tool_use", "id"):
                raise bad_request(
                    f"messages.{i}.content.0: unexpected `tool_use_id` found in `tool_result` blocks: "
                    f"{tool_use_id}. Each `tool_result` block must have a corresponding `tool_use` "
                    "block in the previous message."
                )
        pending = _ids(m["content"], "tool_use", "id")
        if pending:
            following = messages[i + 1] if i + 1 < len(messages) else None
            answered = _ids(following["content"], "tool_result", "tool_use_id") if following else []
            missing = [t for t in pending if t not in answered]
            if missing:
                raise bad_request(
                    f"messages.{i}: `tool_use` ids were found without `tool_result` blocks immediately "
                    f"after: {', '.join(missing)}. Each `tool_use` block must have a corresponding "
                    "`tool_result` block in the next message."
                )


@dataclass
class ReplyCall:
    system: str
    messages: list[dict]
    tools: list[dict]

    @property
    def text(self) -> str:
        """Everything the model could see on this call, as one string."""
        return self.system + "\n" + "\n".join(_text_of(m["content"]) for m in self.messages)

    @property
    def history_text(self) -> str:
        """The verbatim history only: every message except the newest one."""
        return "\n".join(_text_of(m["content"]) for m in self.messages[:-1])


@dataclass
class FakeLLM:
    calls: list[ReplyCall] = field(default_factory=list)
    summarize_calls: list[list[Message]] = field(default_factory=list)
    reply_delay_s: float = 0.0
    """How long a reply 'takes'. Real Claude calls take seconds; most tests use 0."""

    async def reply(self, system: str, messages: list[dict], tools: list[dict]) -> LLMTurn:
        self.calls.append(ReplyCall(system, [dict(m) for m in messages], list(tools)))
        n = len(self.calls)
        validate(messages)
        if self.reply_delay_s:
            await asyncio.sleep(self.reply_delay_s)

        # Scripted tool use: "look up order 4417" in the newest user text -> call get_order.
        last = messages[-1]
        if isinstance(last["content"], str) and (match := LOOKUP.search(last["content"])):
            call = {
                "type": "tool_use",
                "id": f"toolu_{n:04d}",
                "name": "get_order",
                "input": {"order_id": match.group(1)},
            }
            return LLMTurn([{"type": "text", "text": "Let me check that order."}, call], "tool_use")
        return LLMTurn([{"type": "text", "text": f"(ack #{n})"}], "end_turn")

    async def summarize(self, previous_summary: str, messages: list[Message]) -> str:
        """A lossless 'summary': appends the messages verbatim.

        This makes "is this turn covered by the summary?" a substring check.
        """
        self.summarize_calls.append(list(messages))
        lines = [f"{m.role}: {m.content}" for m in messages]
        return "\n".join(([previous_summary] if previous_summary else []) + lines)

    @property
    def last(self) -> ReplyCall:
        return self.calls[-1]
