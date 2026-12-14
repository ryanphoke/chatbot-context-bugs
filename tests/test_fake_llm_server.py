"""The fake model server answers like the real APIs and rejects what they reject."""

from __future__ import annotations

import json

import anthropic
import httpx
import pytest

from fake_llm import FakeLLMServer


@pytest.fixture(scope="module")
def fake():
    with FakeLLMServer() as server:
        yield server


@pytest.fixture(autouse=True)
def _reset(fake):
    fake.reset()


OPENAI_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_order",
            "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}},
        },
    }
]
ANTHROPIC_TOOLS = [
    {"name": "get_order", "input_schema": {"type": "object", "properties": {"order_id": {"type": "string"}}}}
]


def openai_chat(fake: FakeLLMServer, messages: list[dict], **extra) -> httpx.Response:
    body = {"model": "gpt-test", "messages": messages} | extra
    return httpx.post(f"{fake.openai_base_url}/chat/completions", json=body, timeout=10)


def test_openai_records_system_and_messages(fake):
    resp = openai_chat(fake, [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Hi"}])
    assert resp.status_code == 200
    assert resp.json()["choices"][0]["message"]["content"] == "(ack #1)"
    assert fake.last.api == "openai"
    assert fake.last.system == "Be brief."
    assert fake.last.messages == [{"role": "user", "text": "Hi"}]


def test_openai_scripted_tool_call(fake):
    resp = openai_chat(
        fake,
        [{"role": "user", "content": [{"type": "text", "text": "Please look up order 4417."}]}],
        tools=OPENAI_TOOLS,
    )
    choice = resp.json()["choices"][0]
    assert choice["finish_reason"] == "tool_calls"
    call = choice["message"]["tool_calls"][0]
    assert call["function"]["name"] == "get_order"
    assert json.loads(call["function"]["arguments"]) == {"order_id": "4417"}


def test_openai_rejects_orphan_tool_result(fake):
    resp = openai_chat(
        fake,
        [{"role": "tool", "tool_call_id": "call_1", "content": "{}"}, {"role": "user", "content": "When?"}],
    )
    assert resp.status_code == 400
    assert "must be a response to a preceeding message with 'tool_calls'" in resp.json()["error"]["message"]
    assert fake.rejected and fake.rejected[0]["api"] == "openai"


def test_openai_rejects_unanswered_tool_call(fake):
    call = {"id": "call_1", "type": "function", "function": {"name": "get_order", "arguments": "{}"}}
    resp = openai_chat(
        fake,
        [
            {"role": "user", "content": "look up order 1"},
            {"role": "assistant", "content": None, "tool_calls": [call]},
            {"role": "user", "content": "Thanks"},
        ],
    )
    assert resp.status_code == 400
    assert "did not have response messages: call_1" in resp.json()["error"]["message"]


def test_openai_accepts_paired_tool_call(fake):
    call = {"id": "call_1", "type": "function", "function": {"name": "get_order", "arguments": "{}"}}
    resp = openai_chat(
        fake,
        [
            {"role": "user", "content": "look up order 1"},
            {"role": "assistant", "content": None, "tool_calls": [call]},
            {"role": "tool", "tool_call_id": "call_1", "content": '{"status": "shipped"}'},
        ],
    )
    assert resp.status_code == 200
    assert "[tool call get_order {}]" in fake.last.text


def test_openai_stream(fake):
    resp = openai_chat(fake, [{"role": "user", "content": "Hi"}], stream=True, stream_options={"include_usage": True})
    events = [line[6:] for line in resp.text.splitlines() if line.startswith("data: ")]
    assert events[-1] == "[DONE]"
    chunks = [json.loads(e) for e in events[:-1]]
    text = "".join(c["choices"][0]["delta"].get("content", "") for c in chunks if c["choices"])
    assert text == "(ack #1)"
    assert chunks[-2]["choices"][0]["finish_reason"] == "stop"
    assert "usage" in chunks[-1]


def test_openai_stream_sends_text_word_by_word_then_tool_call(fake):
    resp = openai_chat(
        fake, [{"role": "user", "content": "Please look up order 4417."}], stream=True, tools=OPENAI_TOOLS
    )
    chunks = [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: {")]
    deltas = [c["choices"][0]["delta"] for c in chunks]
    assert [d["content"] for d in deltas if d.get("content")] == ["Let ", "me ", "check ", "that ", "order."]
    call = next(d["tool_calls"][0] for d in deltas if "tool_calls" in d)
    assert json.loads(call["function"]["arguments"]) == {"order_id": "4417"}
    assert chunks[-1]["choices"][0]["finish_reason"] == "tool_calls"


async def test_anthropic_sdk_round_trip(fake):
    client = anthropic.AsyncAnthropic(base_url=fake.url, api_key="test")
    reply = await client.messages.create(
        model="claude-test",
        max_tokens=100,
        system="Known facts: none",
        messages=[{"role": "user", "content": "Please look up order 9902."}],
        tools=ANTHROPIC_TOOLS,
    )
    assert reply.stop_reason == "tool_use"
    tool_use = next(b for b in reply.content if b.type == "tool_use")
    assert tool_use.input == {"order_id": "9902"}
    assert fake.last.api == "anthropic"
    assert fake.last.system == "Known facts: none"


async def test_anthropic_sdk_stream(fake):
    client = anthropic.AsyncAnthropic(base_url=fake.url, api_key="test")
    async with client.messages.stream(
        model="claude-test",
        max_tokens=100,
        messages=[{"role": "user", "content": "Please look up order 9902."}],
        tools=ANTHROPIC_TOOLS,
    ) as stream:
        pieces = [text async for text in stream.text_stream]
        final = await stream.get_final_message()
    assert pieces == ["Let ", "me ", "check ", "that ", "order."]
    assert final.stop_reason == "tool_use"
    tool_use = next(b for b in final.content if b.type == "tool_use")
    assert tool_use.input == {"order_id": "9902"}


async def test_anthropic_sdk_stream_sees_400_for_orphan_tool_result(fake):
    client = anthropic.AsyncAnthropic(base_url=fake.url, api_key="test", max_retries=0)
    bad = [{"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "{}"}]}]
    with pytest.raises(anthropic.BadRequestError, match="unexpected `tool_use_id`"):
        async with client.messages.stream(model="claude-test", max_tokens=100, messages=bad) as stream:
            await stream.get_final_message()


async def test_anthropic_sdk_sees_400_for_orphan_tool_result(fake):
    client = anthropic.AsyncAnthropic(base_url=fake.url, api_key="test", max_retries=0)
    with pytest.raises(anthropic.BadRequestError, match="unexpected `tool_use_id`"):
        await client.messages.create(
            model="claude-test",
            max_tokens=100,
            messages=[
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "{}"}]},
            ],
        )


def test_calls_endpoint_and_reset(fake):
    openai_chat(fake, [{"role": "user", "content": "Hi"}])
    data = httpx.get(f"{fake.url}/_fake/calls").json()
    assert len(data["calls"]) == 1
    assert data["calls"][0]["text"].endswith("Hi")
    httpx.post(f"{fake.url}/_fake/reset")
    assert httpx.get(f"{fake.url}/_fake/calls").json()["calls"] == []


def test_no_tool_call_when_the_request_offers_no_tools(fake):
    """A summary request quoting "look up order 4417" must get text back, not a tool call."""
    resp = openai_chat(fake, [{"role": "user", "content": "Summarize: USER: Please look up order 4417."}])
    assert resp.json()["choices"][0]["finish_reason"] == "stop"
