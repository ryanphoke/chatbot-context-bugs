"""FastAPI app: chat endpoint, conversation storage, facts API.

Run:  uvicorn app.main:app --reload
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, nullcontext

import anthropic
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .config import Bug, Settings
from .context import LLM, ContextBuilder, LLMTurn, WorkingMemory
from .llm import AnthropicLLM, ClaudeNotConfigured, ClaudeRefusal
from .memory import FactsReader, SessionHistoryCache
from .store import NewMessage, SessionOwnershipError, Store
from .tools import TOOLS, render_blocks, tool_result_block

log = logging.getLogger("agent_demo")

MAX_TOOL_ROUNDS = 5
"""How many rounds of tool calls one turn may make before the request is abandoned."""

# Block types worth keeping in stored history. Thinking blocks are bound to the
# exact conversation that produced them; since context building trims and
# summarizes the history, they would no longer match on a later turn. They are
# passed back unchanged within the turn's own tool loop, then dropped.
STORED_BLOCK_TYPES = {"text", "tool_use"}


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=200)
    user_id: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1)


class ContextInfo(BaseModel):
    window_message_ids: list[int]
    summarized_through: int
    summary_chars: int
    facts_used: dict[str, str]
    estimated_tokens: int


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    tool_calls: list[str] = Field(default_factory=list)
    context: ContextInfo


class FactValue(BaseModel):
    value: str = Field(min_length=1)


class Runtime:
    """Everything the endpoints share. One per app instance (= one per worker)."""

    def __init__(self, settings: Settings, llm: LLM | None = None):
        self.settings = settings
        self._llm = llm
        self.store: Store | None = None
        self.builder: ContextBuilder | None = None
        self.history: SessionHistoryCache | None = None
        self.shared_memory = WorkingMemory()  # only used by the SHARED_MEMORY bug
        self.pending_writes: set[asyncio.Task] = set()

    async def start(self) -> None:
        s = self.settings
        if s.bugs:
            log.warning("BUG ZOO ACTIVE: %s", ", ".join(sorted(b.value for b in s.bugs)))
        if self._llm is None:
            self._llm = AnthropicLLM(model=s.model)
        self.store = await Store.connect(s.database_url, write_latency_s=s.write_latency_s)
        self.history = SessionHistoryCache(self.store, trust_blindly=s.has(Bug.STALE_SESSION_CACHE))
        facts = FactsReader(self.store, cache_ttl_s=s.facts_cache_ttl_s if s.has(Bug.STALE_FACTS_CACHE) else None)
        self.builder = ContextBuilder(s, self.store, self._llm, self.history, facts)

    async def stop(self) -> None:
        if self.pending_writes:
            await asyncio.gather(*self.pending_writes, return_exceptions=True)
        if self.store:
            await self.store.close()

    @property
    def llm(self) -> LLM:
        assert self._llm is not None
        return self._llm

    def memory_for_request(self) -> WorkingMemory:
        if self.settings.has(Bug.SHARED_MEMORY):
            return self.shared_memory  # BUG: one object for every user and session
        return WorkingMemory()

    def turn_lock(self, session_id: str):
        assert self.store
        if self.settings.has(Bug.CONCURRENT_TURNS):
            # BUG: no per-session lock. Two messages sent at the same moment
            # (double-click, retry, two tabs) both build their context before
            # either is saved, so each is answered as if the other never happened.
            return nullcontext()
        return self.store.session_lock(session_id)

    async def persist_turn(self, session_id: str, messages: list[NewMessage]) -> None:
        assert self.store and self.history
        stored = await self.store.append_turn(session_id, messages)
        self.history.on_write(session_id, stored)

    async def run_turn(self, system: str, messages: list[dict]) -> tuple[LLMTurn, list[NewMessage]]:
        """Call the model, running any tools it asks for, until it answers.

        Returns the final model turn and the tool messages to store with the
        turn: one (assistant tool_use, user tool_result) pair per round.
        """
        convo = list(messages)
        tool_messages: list[NewMessage] = []
        for _ in range(MAX_TOOL_ROUNDS):
            turn = await self.llm.reply(system, convo, TOOLS)
            if turn.stop_reason != "tool_use" or not turn.tool_uses:
                return turn, tool_messages
            results = [tool_result_block(b) for b in turn.tool_uses]
            convo.append({"role": "assistant", "content": turn.content})
            convo.append({"role": "user", "content": results})
            kept = [b for b in turn.content if b.get("type") in STORED_BLOCK_TYPES]
            tool_messages.append(NewMessage("assistant", render_blocks(kept), kept))
            tool_messages.append(NewMessage("user", render_blocks(results), results))
        raise HTTPException(
            502,
            f"Still calling tools after {MAX_TOOL_ROUNDS} rounds. Nothing was saved; please retry.",
        )


def create_app(settings: Settings | None = None, llm: LLM | None = None) -> FastAPI:
    runtime = Runtime(settings or Settings.from_env(), llm)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        await runtime.start()
        try:
            yield
        finally:
            await runtime.stop()

    app = FastAPI(title="Agent memory/context demo", lifespan=lifespan)
    app.state.runtime = runtime

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True, "bugs": sorted(b.value for b in runtime.settings.bugs)}

    @app.post("/chat", response_model=ChatResponse)
    async def chat(req: ChatRequest) -> ChatResponse:
        assert runtime.store and runtime.builder
        try:
            await runtime.store.ensure_session(req.session_id, req.user_id)
        except SessionOwnershipError:
            raise HTTPException(403, "This session belongs to a different user.") from None

        # One turn at a time per session: build the context, call Claude and
        # commit the turn while holding the session's lock, so a message sent
        # meanwhile waits and then sees this turn.
        async with runtime.turn_lock(req.session_id):
            memory = runtime.memory_for_request()
            try:
                ctx = await runtime.builder.build(req.session_id, req.user_id, req.message, memory)
                final, tool_messages = await runtime.run_turn(ctx.system, ctx.messages)
            except ClaudeRefusal as exc:
                raise HTTPException(422, str(exc)) from exc
            except ClaudeNotConfigured as exc:
                raise HTTPException(503, str(exc)) from exc
            except anthropic.APIStatusError as exc:
                log.error("Claude API error %s: %s", exc.status_code, exc.message)
                raise HTTPException(502, "The language model request failed. Nothing was saved; please retry.") from exc
            except anthropic.APIConnectionError as exc:
                raise HTTPException(
                    503, "Could not reach the language model. Nothing was saved; please retry."
                ) from exc

            reply = final.text
            turn_messages = [NewMessage("user", req.message), *tool_messages, NewMessage("assistant", reply)]

            if runtime.settings.has(Bug.WRITE_READ_RACE):
                # BUG: "don't make the user wait for the DB". The response goes out
                # before the turn is committed, so a fast follow-up message builds
                # its context from a history that doesn't contain this turn yet.
                task = asyncio.create_task(runtime.persist_turn(req.session_id, turn_messages))
                runtime.pending_writes.add(task)
                task.add_done_callback(runtime.pending_writes.discard)
            else:
                await runtime.persist_turn(req.session_id, turn_messages)

        return ChatResponse(
            session_id=req.session_id,
            reply=reply,
            tool_calls=[
                f"{b['name']}({', '.join(f'{k}={v!r}' for k, v in (b.get('input') or {}).items())})"
                for m in tool_messages
                for b in (m.blocks or [])
                if b.get("type") == "tool_use"
            ],
            context=ContextInfo(
                window_message_ids=ctx.window_ids,
                summarized_through=ctx.summary.summarized_through,
                summary_chars=len(ctx.summary.summary),
                facts_used=ctx.facts,
                estimated_tokens=ctx.estimated_tokens,
            ),
        )

    @app.get("/sessions/{session_id}/messages")
    async def get_messages(session_id: str) -> list[dict]:
        assert runtime.store
        return [m.__dict__ for m in await runtime.store.list_messages(session_id)]

    @app.get("/users/{user_id}/facts")
    async def get_facts(user_id: str) -> dict[str, str]:
        assert runtime.store
        return await runtime.store.get_facts(user_id)

    @app.put("/users/{user_id}/facts/{key}")
    async def put_fact(user_id: str, key: str, body: FactValue) -> dict:
        assert runtime.store
        await runtime.store.upsert_fact(user_id, key, body.value)
        return {"user_id": user_id, "key": key, "value": body.value}

    @app.delete("/users/{user_id}/facts/{key}", status_code=204)
    async def delete_fact(user_id: str, key: str) -> None:
        assert runtime.store
        if not await runtime.store.delete_fact(user_id, key):
            raise HTTPException(404, "No such fact.")

    return app


app = create_app()
