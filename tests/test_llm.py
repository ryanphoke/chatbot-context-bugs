"""The real Claude wrapper, with the SDK client mocked out (no network, no cost)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.llm import AnthropicLLM, ClaudeNotConfigured, ClaudeRefusal
from app.store import Message


def fake_client(stop_reason="end_turn", text="Hello!"):
    response = SimpleNamespace(
        stop_reason=stop_reason,
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
    )
    create = AsyncMock(return_value=response)
    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create))), create


async def test_reply_sends_system_and_messages_and_returns_text():
    client, create = fake_client(text="Hi there")
    llm = AnthropicLLM(client=client)

    out = await llm.reply("SYS", [{"role": "user", "content": "hello"}])

    assert out == "Hi there"
    kwargs = create.await_args.kwargs
    assert kwargs["model"] == "claude-opus-5-5"
    assert kwargs["system"] == "SYS"
    assert kwargs["messages"] == [{"role": "user", "content": "hello"}]
    assert kwargs["fallbacks"] == "default"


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
        await AnthropicLLM(client=client).reply("SYS", [{"role": "user", "content": "x"}])


async def test_missing_credentials_become_a_clear_error():
    create = AsyncMock(side_effect=TypeError("Could not resolve authentication method. ..."))
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    with pytest.raises(ClaudeNotConfigured):
        await AnthropicLLM(client=client).reply("SYS", [{"role": "user", "content": "x"}])
