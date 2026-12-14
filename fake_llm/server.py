"""The fake model server.

Endpoints:
- POST /v1/chat/completions   OpenAI Chat Completions (streaming and non-streaming)
- POST /v1/messages           Anthropic Messages (streaming and non-streaming)
- GET  /_fake/calls           every request received, normalized (see Call)
- POST /_fake/reset           forget recorded calls

Replies are scripted, so tests are deterministic and free:
- If the newest user message says "look up order <n>" and the request offers
  tools, the model calls the `get_order` tool with that order id. (Requests
  without tools, such as summaries, always get text.)
- Otherwise it answers "(ack #<n>)", where n counts the calls so far.

Like the real APIs, it rejects a request whose tool calls and tool results don't
pair up, with a 400 carrying the same kind of message. That is how the
"trimming split a tool call from its result" bug shows up in production.
"""

from __future__ import annotations

import json
import re
import socket
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

LOOKUP = re.compile(r"look up order (\d+)", re.IGNORECASE)


@dataclass
class Call:
    """One request to the fake model, reduced to what tests need."""

    api: str  # "openai" or "anthropic"
    system: str
    messages: list[dict[str, str]]  # {"role": ..., "text": ...}, in order
    tools: list[str]
    raw: dict[str, Any] = field(repr=False)

    @property
    def text(self) -> str:
        """Everything the model could see on this call, as one string."""
        return self.system + "\n" + "\n".join(m["text"] for m in self.messages)


class InvalidRequest(Exception):
    def __init__(self, message: str, param: str | None = None):
        super().__init__(message)
        self.message = message
        self.param = param


# --------------------------------------------------------------------------
# OpenAI Chat Completions
# --------------------------------------------------------------------------


def _openai_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return "\n".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")


def _openai_validate(messages: list[dict]) -> None:
    """The tool-call pairing rules the OpenAI API enforces."""
    for i, m in enumerate(messages):
        if m.get("role") == "tool":
            # Walk back over earlier tool messages to the assistant turn that asked for this result.
            j = i - 1
            while j >= 0 and messages[j].get("role") == "tool":
                j -= 1
            calls: list[dict] = []
            if j >= 0 and messages[j].get("role") == "assistant":
                calls = messages[j].get("tool_calls") or []
            if m.get("tool_call_id") not in {c.get("id") for c in calls}:
                raise InvalidRequest(
                    "Invalid parameter: messages with role 'tool' must be a response to a preceeding "
                    "message with 'tool_calls'.",
                    param=f"messages.[{i}].role",
                )
        if m.get("role") == "assistant" and m.get("tool_calls"):
            answered = set()
            for follow in messages[i + 1 :]:
                if follow.get("role") != "tool":
                    break
                answered.add(follow.get("tool_call_id"))
            missing = [c["id"] for c in m["tool_calls"] if c.get("id") not in answered]
            if missing:
                raise InvalidRequest(
                    "An assistant message with 'tool_calls' must be followed by tool messages responding to "
                    "each 'tool_call_id'. The following tool_call_ids did not have response messages: "
                    + ", ".join(missing),
                    param="messages",
                )


def _openai_call(body: dict) -> Call:
    system_parts, messages = [], []
    for m in body.get("messages", []):
        role = m.get("role")
        if role in ("system", "developer"):
            system_parts.append(_openai_text(m.get("content")))
            continue
        text = _openai_text(m.get("content"))
        for c in m.get("tool_calls") or []:
            fn = c.get("function", {})
            text += f"\n[tool call {fn.get('name')} {fn.get('arguments')}]"
        messages.append({"role": role, "text": text.strip()})
    tools = [t.get("function", {}).get("name", "") for t in body.get("tools") or []]
    return Call("openai", "\n".join(system_parts), messages, tools, body)


def _newest_user_text(call: Call) -> str | None:
    last = call.messages[-1] if call.messages else None
    return last["text"] if last and last["role"] == "user" else None


def _openai_reply(body: dict, n: int, call: Call) -> dict:
    model = body.get("model", "fake-model")
    text = _newest_user_text(call)
    if call.tools and text and (match := LOOKUP.search(text)):
        message: dict[str, Any] = {
            "role": "assistant",
            "content": "Let me check that order.",
            "tool_calls": [
                {
                    "id": f"call_{n:04d}",
                    "type": "function",
                    "function": {"name": "get_order", "arguments": json.dumps({"order_id": match.group(1)})},
                }
            ],
        }
        finish = "tool_calls"
    else:
        message = {"role": "assistant", "content": f"(ack #{n})"}
        finish = "stop"
    return {
        "id": f"chatcmpl-fake{n:04d}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "message": message, "finish_reason": finish, "logprobs": None}],
        "usage": {
            "prompt_tokens": len(call.text) // 4,
            "completion_tokens": 8,
            "total_tokens": len(call.text) // 4 + 8,
        },
    }


def _openai_stream(reply: dict, include_usage: bool):
    """The same reply as a Chat Completions SSE stream."""
    base = {k: reply[k] for k in ("id", "created", "model")} | {"object": "chat.completion.chunk"}
    choice = reply["choices"][0]
    msg = choice["message"]
    # Text arrives a word at a time, as it does from the real API.
    words = _words(msg.get("content") or "")
    deltas: list[dict[str, Any]] = [{"role": "assistant", "content": words[0] if words else ""}]
    deltas += [{"content": w} for w in words[1:]]
    if msg.get("tool_calls"):
        deltas.append({"tool_calls": [dict(c, index=i) for i, c in enumerate(msg["tool_calls"])]})
    chunks = [base | {"choices": [{"index": 0, "delta": d, "finish_reason": None}]} for d in deltas]
    chunks.append(base | {"choices": [{"index": 0, "delta": {}, "finish_reason": choice["finish_reason"]}]})
    if include_usage:
        chunks.append(base | {"choices": [], "usage": reply["usage"]})
    for chunk in chunks:
        yield f"data: {json.dumps(chunk)}\n\n"
    yield "data: [DONE]\n\n"


def _words(text: str) -> list[str]:
    """Split text into stream deltas that join back to exactly the same text."""
    return re.findall(r"\S+\s*|\s+", text)


# --------------------------------------------------------------------------
# Anthropic Messages
# --------------------------------------------------------------------------


def _anthropic_blocks(content: Any) -> list[dict]:
    return [{"type": "text", "text": content}] if isinstance(content, str) else list(content or [])


def _anthropic_ids(content: Any, block_type: str, key: str) -> list[str]:
    return [b[key] for b in _anthropic_blocks(content) if b.get("type") == block_type]


def _anthropic_validate(messages: list[dict]) -> None:
    """The structural checks the Messages API applies to tool blocks."""
    if not messages or messages[0].get("role") != "user":
        raise InvalidRequest("messages.0: the first message must use the `user` role")
    for i, m in enumerate(messages):
        for tool_use_id in _anthropic_ids(m.get("content"), "tool_result", "tool_use_id"):
            prev = messages[i - 1] if i > 0 else None
            if (
                not prev
                or prev.get("role") != "assistant"
                or tool_use_id not in _anthropic_ids(prev.get("content"), "tool_use", "id")
            ):
                raise InvalidRequest(
                    f"messages.{i}.content.0: unexpected `tool_use_id` found in `tool_result` blocks: "
                    f"{tool_use_id}. Each `tool_result` block must have a corresponding `tool_use` "
                    "block in the previous message."
                )
        pending = _anthropic_ids(m.get("content"), "tool_use", "id")
        if pending:
            following = messages[i + 1] if i + 1 < len(messages) else None
            answered = _anthropic_ids(following.get("content"), "tool_result", "tool_use_id") if following else []
            missing = [t for t in pending if t not in answered]
            if missing:
                raise InvalidRequest(
                    f"messages.{i}: `tool_use` ids were found without `tool_result` blocks immediately "
                    f"after: {', '.join(missing)}. Each `tool_use` block must have a corresponding "
                    "`tool_result` block in the next message."
                )


def _anthropic_text(content: Any) -> str:
    parts = []
    for b in _anthropic_blocks(content):
        if b.get("type") == "text":
            parts.append(b.get("text", ""))
        elif b.get("type") == "tool_use":
            parts.append(f"[tool call {b.get('name')} {json.dumps(b.get('input'))}]")
        elif b.get("type") == "tool_result":
            c = b.get("content")
            parts.append(c if isinstance(c, str) else _anthropic_text(c))
    return "\n".join(parts)


def _anthropic_call(body: dict) -> Call:
    system = body.get("system") or ""
    if not isinstance(system, str):
        system = "\n".join(b.get("text", "") for b in system)
    messages = [{"role": m.get("role"), "text": _anthropic_text(m.get("content"))} for m in body.get("messages", [])]
    tools = [t.get("name", "") for t in body.get("tools") or []]
    return Call("anthropic", system, messages, tools, body)


def _anthropic_reply(body: dict, n: int, call: Call) -> dict:
    last = (body.get("messages") or [{}])[-1]
    text = last.get("content") if isinstance(last.get("content"), str) else None
    if text is None and last.get("role") == "user":
        blocks = [b for b in _anthropic_blocks(last.get("content")) if b.get("type") == "text"]
        text = blocks[-1]["text"] if blocks else None
    if call.tools and text and (match := LOOKUP.search(text)):
        content: list[dict] = [
            {"type": "text", "text": "Let me check that order."},
            {"type": "tool_use", "id": f"toolu_{n:04d}", "name": "get_order", "input": {"order_id": match.group(1)}},
        ]
        stop = "tool_use"
    else:
        content = [{"type": "text", "text": f"(ack #{n})"}]
        stop = "end_turn"
    return {
        "id": f"msg_fake{n:04d}",
        "type": "message",
        "role": "assistant",
        "model": body.get("model", "fake-model"),
        "content": content,
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {"input_tokens": len(call.text) // 4, "output_tokens": 8},
    }


def _anthropic_stream(reply: dict):
    """The same reply as a Messages API SSE stream."""

    def event(name: str, data: dict) -> str:
        return f"event: {name}\ndata: {json.dumps(data)}\n\n"

    start = reply | {"content": [], "stop_reason": None, "usage": reply["usage"] | {"output_tokens": 1}}
    yield event("message_start", {"type": "message_start", "message": start})
    for i, block in enumerate(reply["content"]):
        if block["type"] == "text":
            yield event(
                "content_block_start",
                {"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}},
            )
            for w in _words(block["text"]):
                delta = {"type": "text_delta", "text": w}
                yield event("content_block_delta", {"type": "content_block_delta", "index": i, "delta": delta})
        else:
            opening = {"type": "tool_use", "id": block["id"], "name": block["name"], "input": {}}
            yield event("content_block_start", {"type": "content_block_start", "index": i, "content_block": opening})
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
            yield event("content_block_delta", {"type": "content_block_delta", "index": i, "delta": delta})
        yield event("content_block_stop", {"type": "content_block_stop", "index": i})
    yield event(
        "message_delta",
        {
            "type": "message_delta",
            "delta": {"stop_reason": reply["stop_reason"], "stop_sequence": None},
            "usage": {"output_tokens": reply["usage"]["output_tokens"]},
        },
    )
    yield event("message_stop", {"type": "message_stop"})


# --------------------------------------------------------------------------
# App
# --------------------------------------------------------------------------


def create_app() -> FastAPI:
    app = FastAPI(title="Fake LLM")
    calls: list[Call] = []
    rejected: list[dict[str, str]] = []
    lock = threading.Lock()
    app.state.calls = calls
    app.state.rejected = rejected

    def record(call: Call) -> int:
        with lock:
            calls.append(call)
            return len(calls)

    def reject(api: str, exc: InvalidRequest) -> JSONResponse:
        with lock:
            rejected.append({"api": api, "message": exc.message})
        if api == "openai":
            error = {"message": exc.message, "type": "invalid_request_error", "param": exc.param, "code": None}
            return JSONResponse({"error": error}, status_code=400)
        error = {"type": "invalid_request_error", "message": exc.message}
        return JSONResponse({"type": "error", "error": error}, status_code=400)

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request) -> Response:
        body = await request.json()
        call = _openai_call(body)
        n = record(call)
        try:
            _openai_validate(body.get("messages", []))
        except InvalidRequest as exc:
            return reject("openai", exc)
        reply = _openai_reply(body, n, call)
        if body.get("stream"):
            include_usage = bool((body.get("stream_options") or {}).get("include_usage"))
            return StreamingResponse(_openai_stream(reply, include_usage), media_type="text/event-stream")
        return JSONResponse(reply)

    @app.post("/v1/messages")
    async def messages(request: Request) -> Response:
        body = await request.json()
        call = _anthropic_call(body)
        n = record(call)
        try:
            _anthropic_validate(body.get("messages", []))
        except InvalidRequest as exc:
            return reject("anthropic", exc)
        reply = _anthropic_reply(body, n, call)
        if body.get("stream"):
            return StreamingResponse(_anthropic_stream(reply), media_type="text/event-stream")
        return JSONResponse(reply)

    @app.get("/_fake/calls")
    async def list_calls() -> dict:
        with lock:
            return {
                "calls": [asdict(c) | {"text": c.text} for c in calls],
                "rejected": list(rejected),
            }

    @app.post("/_fake/reset")
    async def reset() -> dict:
        with lock:
            calls.clear()
            rejected.clear()
        return {"ok": True}

    return app


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class FakeLLMServer:
    """Runs the fake in a background thread, for use from Python tests.

    with FakeLLMServer() as fake:
        ...point the app at fake.openai_base_url...
        assert "Alice" not in fake.last.system
    """

    def __init__(self, port: int | None = None):
        self.port = port or _free_port()
        self.app = create_app()
        self._server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="warning"))
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def openai_base_url(self) -> str:
        return f"{self.url}/v1"

    @property
    def calls(self) -> list[Call]:
        return list(self.app.state.calls)

    @property
    def rejected(self) -> list[dict[str, str]]:
        return list(self.app.state.rejected)

    @property
    def last(self) -> Call:
        return self.app.state.calls[-1]

    def reset(self) -> None:
        self.app.state.calls.clear()
        self.app.state.rejected.clear()

    def start(self) -> FakeLLMServer:
        self._thread.start()
        deadline = time.monotonic() + 10
        while not self._server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("fake model server did not start")
            time.sleep(0.02)
        return self

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=5)

    def __enter__(self) -> FakeLLMServer:
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()
