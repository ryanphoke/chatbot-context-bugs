"""How the black-box tests reach the app under test.

The tests only need two things from an app: "send a chat message as this user in
this session" and "store a fact about this user". A Target wraps those two calls.
Porting the suite to a client's chatbot means writing one small Target for their
endpoints and starting their app with its model SDK pointed at the fake server.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Protocol

import httpx

REPO = Path(__file__).resolve().parent.parent
NEXTJS_DIR = REPO / "examples" / "nextjs"
NEXTJS_BUGS = (
    "trim_newest",
    "split_tool_pair",
    "shared_memory",
    "stale_facts_cache",
    "tool_output_bloat",
    "unbound_session",
)
# The FastAPI app (app/) has nine bug modes; these are the ones visible from outside.
FASTAPI_BUGS = ("trim_newest", "split_tool_pair", "shared_memory", "stale_facts_cache", "tool_output_bloat")


@dataclass
class ChatResult:
    """One chat turn as the user experienced it."""

    status: int
    reply: str
    error: str | None = None
    tool_calls: list[tuple[str, dict]] = field(default_factory=list)
    input_tokens: int | None = None  # every model request in the turn, summed
    first_request_input_tokens: int | None = None  # the stored history's cost, before any tool calls

    @property
    def ok(self) -> bool:
        return self.status == 200 and self.error is None

    def describe(self) -> str:
        return f"HTTP {self.status}, reply {self.reply!r}" + (f", error {self.error!r}" if self.error else "")


class Target(Protocol):
    def chat(self, session_id: str, user_id: str, message: str) -> ChatResult: ...
    def set_fact(self, user_id: str, key: str, value: str) -> None: ...
    def stop(self) -> None: ...


def read_ui_message_stream(resp: httpx.Response) -> ChatResult:
    """Read a Vercel AI SDK UI message stream (what `useChat` consumes) to the end.

    A streamed reply always starts with HTTP 200. If the model call fails part way,
    the failure arrives as an `error` chunk inside the stream, so it has to be read
    to know whether the turn worked.
    """
    result = ChatResult(resp.status_code, "")
    reply = []
    for line in resp.text.splitlines():
        if not line.startswith("data: {"):
            continue
        chunk = json.loads(line[6:])
        kind = chunk["type"]
        if kind == "text-delta":
            reply.append(chunk["delta"])
        elif kind == "text-start" and reply:
            reply.append("\n\n")  # a new text block, e.g. the answer after a tool call
        elif kind == "error":
            result.error = chunk["errorText"]
        elif kind == "tool-input-available":
            result.tool_calls.append((chunk["toolName"], chunk["input"]))
        elif kind in ("finish", "message-metadata") and chunk.get("messageMetadata"):
            meta = chunk["messageMetadata"]
            if "stepInputTokens" in meta and result.first_request_input_tokens is None:
                result.first_request_input_tokens = meta["stepInputTokens"]
            if "inputTokens" in meta:
                result.input_tokens = meta["inputTokens"]
    result.reply = "".join(reply)
    return result


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class NextjsTarget:
    """examples/nextjs, started with `next start` (run `npm run build` there first)."""

    def __init__(
        self,
        *,
        fake_url: str | None,
        db_path: Path,
        bug_modes: str,
        max_history_messages: int,
        provider: str = "openai",
        extra_env: dict[str, str] | None = None,
    ):
        """fake_url=None leaves the model settings to the environment (the real API)."""
        if not (NEXTJS_DIR / ".next" / "BUILD_ID").exists():
            raise RuntimeError("examples/nextjs is not built. Run `npm ci && npm run build` in examples/nextjs.")
        self.port = _free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        fake_env = {}
        if fake_url is not None:
            fake_env = {
                "OPENAI_BASE_URL": f"{fake_url}/v1",
                "OPENAI_API_KEY": "test-key",
                "ANTHROPIC_BASE_URL": f"{fake_url}/v1",
                "ANTHROPIC_API_KEY": "test-key",
            }
        env = (
            os.environ
            | fake_env
            | (extra_env or {})
            | {
                "CHAT_PROVIDER": provider,
                "DB_PATH": str(db_path),
                "BUG_MODES": bug_modes,
                "MAX_HISTORY_MESSAGES": str(max_history_messages),
                "NEXT_TELEMETRY_DISABLED": "1",
                "NODE_NO_WARNINGS": "1",
            }
        )
        next_bin = NEXTJS_DIR / "node_modules" / "next" / "dist" / "bin" / "next"
        self.log_path = db_path.with_suffix(".log")
        self._log = self.log_path.open("w", encoding="utf-8")
        self.proc = subprocess.Popen(
            ["node", str(next_bin), "start", "-p", str(self.port), "-H", "127.0.0.1"],
            cwd=NEXTJS_DIR,
            env=env,
            stdout=self._log,
            stderr=subprocess.STDOUT,
        )
        self.client = httpx.Client(base_url=self.base_url, timeout=300)
        _wait_until_up(self.proc, self.client, "/", self.log_path)

    def chat(self, session_id: str, user_id: str, message: str) -> ChatResult:
        resp = self.client.post("/api/chat", json={"session_id": session_id, "user_id": user_id, "message": message})
        if resp.headers.get("content-type", "").startswith("text/event-stream"):
            return read_ui_message_stream(resp)
        return ChatResult(resp.status_code, "", resp.text)

    def set_fact(self, user_id: str, key: str, value: str) -> None:
        resp = self.client.put(f"/api/users/{user_id}/facts/{key}", json={"value": value})
        assert resp.status_code == 200, resp.text

    def stop(self) -> None:
        _stop(self.proc, self.client, self._log)


class FastapiTarget:
    """The Python app in app/ (FastAPI, PostgreSQL, the anthropic SDK), started with uvicorn.

    Needs PostgreSQL: `docker compose up -d db`, or DATABASE_URL pointing at one.
    """

    def __init__(self, *, fake_url: str | None, db_path: Path, bug_modes: str, max_history_messages: int):
        self.port = _free_port()
        env = os.environ | {
            "BUG_MODES": bug_modes,
            "RECENT_MESSAGES": str(max_history_messages),
            # This app also trims to a token budget. Room for one full order lookup,
            # not for two of the long messages in the trimming test.
            "HISTORY_TOKEN_BUDGET": "1000",
        }
        if fake_url is not None:
            env |= {"ANTHROPIC_BASE_URL": fake_url, "ANTHROPIC_API_KEY": "test-key"}
        self.log_path = db_path.with_suffix(".log")
        self._log = self.log_path.open("w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=REPO,
            env=env,
            stdout=self._log,
            stderr=subprocess.STDOUT,
        )
        self.client = httpx.Client(base_url=f"http://127.0.0.1:{self.port}", timeout=300)
        _wait_until_up(self.proc, self.client, "/health", self.log_path)

    def chat(self, session_id: str, user_id: str, message: str) -> ChatResult:
        resp = self.client.post("/chat", json={"session_id": session_id, "user_id": user_id, "message": message})
        if resp.status_code != 200:
            return ChatResult(resp.status_code, "", resp.text)
        data = resp.json()
        return ChatResult(200, data["reply"])

    def set_fact(self, user_id: str, key: str, value: str) -> None:
        resp = self.client.put(f"/users/{user_id}/facts/{key}", json={"value": value})
        assert resp.status_code in (200, 204), resp.text

    def stop(self) -> None:
        _stop(self.proc, self.client, self._log)


def _wait_until_up(proc: subprocess.Popen, client: httpx.Client, path: str, log_path: Path) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"the app exited early; see {log_path}")
        try:
            if client.get(path).status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"the app did not come up within 60 s; see {log_path}")


def _stop(proc: subprocess.Popen, client: httpx.Client, log) -> None:
    client.close()
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()


TARGETS: dict[str, Callable[..., Target]] = {
    "nextjs": partial(NextjsTarget, provider="openai"),
    "nextjs-anthropic": partial(NextjsTarget, provider="anthropic"),
    "fastapi": FastapiTarget,
}

# Which bug modes each target's app can switch on.
TARGET_BUGS = {"nextjs": NEXTJS_BUGS, "nextjs-anthropic": NEXTJS_BUGS, "fastapi": FASTAPI_BUGS}


def describe_failure_log(target: object) -> str:
    log = getattr(target, "log_path", None)
    if log and Path(log).exists():
        tail = Path(log).read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
        return "\nApp log (last lines):\n" + "\n".join(tail)
    return ""


if __name__ == "__main__":  # pragma: no cover
    sys.exit("Import this module from the black-box tests; see blackbox/README.md.")
