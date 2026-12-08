"""A stand-in for Claude that records exactly what it was sent.

Every context bug ultimately shows up as "the model was sent the wrong
thing", so the tests assert on these recordings, not on generated text.
Fast, free and deterministic.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from app.store import Message


@dataclass
class ReplyCall:
    system: str
    messages: list[dict]

    @property
    def text(self) -> str:
        """Everything the model could see on this turn, as one string."""
        return self.system + "\n" + "\n".join(m["content"] for m in self.messages)


@dataclass
class FakeLLM:
    calls: list[ReplyCall] = field(default_factory=list)
    summarize_calls: list[list[Message]] = field(default_factory=list)
    reply_delay_s: float = 0.0
    """How long a reply 'takes'. Real Claude calls take seconds; most tests use 0."""

    async def reply(self, system: str, messages: list[dict]) -> str:
        self.calls.append(ReplyCall(system, [dict(m) for m in messages]))
        n = len(self.calls)
        if self.reply_delay_s:
            await asyncio.sleep(self.reply_delay_s)
        return f"(ack #{n})"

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
