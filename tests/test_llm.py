"""The real Claude wrapper, with the SDK client mocked out (no network, no cost)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import anthropic
import pytest

from app.llm import AnthropicLLM, ClaudeNotConfigured, ClaudeRefusal
from app.store import Message
from app.tools import TOOLS


def block(**fields):
    """Stand-in for an SDK content block (attribute access plus to_dict)."""
    return SimpleNamespace(**fields, to_dict=lambda: dict(fields))


def fake_client(stop_reason="end_turn", text="Hello!", extra=()):
    response = SimpleNamespace(
        stop_reason=stop_reason,
        content=[block(type="thinking", thinking="", signature="sig"), block(type="text", text=text), *extra],
    )
    create = AsyncMock(return_value=response)
    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create))), create


async def test_reply_sends_system_messages_and_tools_and_returns_blocks():
    client, create = fake_client(text="Hi there")
    llm = AnthropicLLM(client=client)

    out = await llm.reply("SYS", [{"role": "user", "content": "hello"}], TOOLS)

    assert out.text == "Hi there" and out.stop_reason == "end_turn"
    kwargs = create.await_args.kwargs
    assert kwargs["model"] == "claude-opus-5-5"
    assert kwargs["system"] == "SYS"
    assert kwargs["messages"] == [{"role": "user", "content": "hello"}]
    assert kwargs["tools"] == TOOLS
    assert kwargs["fallbacks"] == "default"


async def test_reply_keeps_thinking_and_tool_use_blocks_unchanged():
    tool_use = block(type="tool_use", id="toolu_1", name="get_order", input={"order_id": "4417"})
    client, _ = fake_client(stop_reason="tool_use", text="Checking.", extra=[tool_use])

    out = await AnthropicLLM(client=client).reply("SYS", [{"role": "user", "content": "x"}], TOOLS)

    assert [b["type"] for b in out.content] == ["thinking", "text", "tool_use"]
    assert out.content[0]["signature"] == "sig"
    assert out.tool_uses == [{"type": "tool_use", "id": "toolu_1", "name": "get_order", "input": {"order_id": "4417"}}]


async def test_summarize_sends_no_tools():
    client, create = fake_client(text="s")
    await AnthropicLLM(client=client).summarize("", [Message(1, "user", "hi")])
    assert create.await_args.kwargs["tools"] is anthropic.omit


async def test_summarize_includes_previous_summary_and_new_messages():
    client, create = fake_client(text="new summary")
    llm = AnthropicLLM(client=client)

    out = await llm.summarize("old summary", [Message(1, "user", "my dog is Rex")])

    assert out == "new summary"
    prompt = create.await_args.kwargs["messages"][0]["content"]
    assert "old summary" in prompt and "USER: my dog is Rex" in prompt


async def test_refusal_is_raised_not_returned_as_text():
    client, _ = fake_client(stop_reason="refusal", text="")
    with pytest.raises(ClaudeRefusal):
        await AnthropicLLM(client=client).reply("SYS", [{"role": "user", "content": "x"}], [])


async def test_missing_credentials_become_a_clear_error():
    create = AsyncMock(side_effect=TypeError("Could not resolve authentication method. ..."))
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    with pytest.raises(ClaudeNotConfigured):
        await AnthropicLLM(client=client).reply("SYS", [{"role": "user", "content": "x"}], [])
