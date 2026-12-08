"""PostgreSQL access. Plain SQL over an asyncpg pool; no ORM."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import asyncpg

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


@dataclass(frozen=True)
class Message:
    id: int
    role: str
    content: str
    blocks: list[dict] | None = None
    """API content blocks for tool turns; None for plain text messages."""

    @property
    def kind(self) -> str:
        """'text', 'tool_use' (assistant calling tools) or 'tool_result' (results sent back)."""
        if self.blocks:
            types = {b.get("type") for b in self.blocks}
            if self.role == "user" and types == {"tool_result"}:
                return "tool_result"
            if self.role == "assistant" and "tool_use" in types:
                return "tool_use"
        return "text"


@dataclass(frozen=True)
class NewMessage:
    """A message about to be stored (no id yet)."""

    role: str
    content: str
    blocks: list[dict] | None = None


@dataclass(frozen=True)
class SummaryState:
    summary: str = ""
    summarized_through: int = 0


def _message(row) -> Message:
    blocks = row["blocks"]
    return Message(row["id"], row["role"], row["content"], json.loads(blocks) if blocks else None)


class SessionOwnershipError(Exception):
    """A request named a session that belongs to a different user."""


# Namespace for this app's advisory locks (first key of the two-int form), so
# they can't collide with advisory locks taken by anything else on the database.
SESSION_LOCK_NAMESPACE = 7301


class Store:
    def __init__(self, pool: asyncpg.Pool, lock_pool: asyncpg.Pool, write_latency_s: float = 0.0):
        self.pool = pool
        # Session locks are held for a whole turn, Claude call included, so they
        # get their own pool. Sharing the main pool would deadlock under load:
        # N requests each holding a lock connection, all waiting for one more.
        self.lock_pool = lock_pool
        self.write_latency_s = write_latency_s

    @classmethod
    async def connect(cls, dsn: str, write_latency_s: float = 0.0) -> Store:
        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=10)
        lock_pool = await asyncpg.create_pool(dsn, min_size=1, max_size=20)
        store = cls(pool, lock_pool, write_latency_s)
        await store.init_schema()
        return store

    async def close(self) -> None:
        await self.pool.close()
        await self.lock_pool.close()

    async def init_schema(self) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(SCHEMA_PATH.read_text())

    # ---- sessions -------------------------------------------------------

    async def ensure_session(self, session_id: str, user_id: str) -> None:
        """Create the session for this user, or verify the user owns it."""
        # DO NOTHING + a plain read, not "DO UPDATE ... RETURNING": a no-op
        # update rewrites the row on every turn and takes a row lock that waits
        # on any in-flight message insert for this session (the FK holds a
        # key-share lock on it), which silently serializes requests.
        async with self.pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO sessions (id, user_id) VALUES ($1, $2) ON CONFLICT (id) DO NOTHING",
                session_id,
                user_id,
            )
            owner = await conn.fetchval("SELECT user_id FROM sessions WHERE id = $1", session_id)
        if owner != user_id:
            raise SessionOwnershipError(session_id)

    @asynccontextmanager
    async def session_lock(self, session_id: str):
        """Serialize turns within one session, across every worker process.

        A transaction-scoped advisory lock: it is released when the block exits,
        on success or on error, and by PostgreSQL itself if the connection dies.
        Different sessions never wait for each other (barring a hash collision,
        which only costs a little extra waiting).
        """
        async with self.lock_pool.acquire() as conn, conn.transaction():
            await conn.execute(
                "SELECT pg_advisory_xact_lock($1, hashtext($2))",
                SESSION_LOCK_NAMESPACE,
                session_id,
            )
            yield

    # ---- messages -------------------------------------------------------

    async def list_messages(self, session_id: str) -> list[Message]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id, role, content, blocks FROM messages WHERE session_id = $1 ORDER BY id",
                session_id,
            )
        return [_message(r) for r in rows]

    async def latest_message_id(self, session_id: str) -> int:
        """Cheap 'version' of a thread: the id of its newest message (0 if empty)."""
        async with self.pool.acquire() as conn:
            value = await conn.fetchval(
                "SELECT COALESCE(MAX(id), 0) FROM messages WHERE session_id = $1",
                session_id,
            )
        return int(value)

    async def append_turn(self, session_id: str, messages: list[NewMessage]) -> list[Message]:
        """Persist every message of one turn in ONE transaction.

        The user message, any tool calls and results, and the reply are stored
        together or not at all, so a thread never ends up with a question and no
        answer, or a tool call with no result (which the API would reject).
        """
        stored = []
        async with self.pool.acquire() as conn, conn.transaction():
            for m in messages:
                row = await conn.fetchrow(
                    """
                        INSERT INTO messages (session_id, role, content, blocks)
                        VALUES ($1, $2, $3, $4::jsonb)
                        RETURNING id, role, content, blocks
                        """,
                    session_id,
                    m.role,
                    m.content,
                    json.dumps(m.blocks) if m.blocks is not None else None,
                )
                stored.append(_message(row))
            if self.write_latency_s:
                # Simulates a slow commit (busy DB, network hop, replica lag).
                await asyncio.sleep(self.write_latency_s)
        return stored

    # ---- summaries ------------------------------------------------------

    async def get_summary(self, session_id: str) -> SummaryState:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT summary, summarized_through FROM session_summaries WHERE session_id = $1",
                session_id,
            )
        if row is None:
            return SummaryState()
        return SummaryState(row["summary"], int(row["summarized_through"]))

    async def save_summary(self, session_id: str, state: SummaryState) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO session_summaries (session_id, summary, summarized_through, updated_at)
                VALUES ($1, $2, $3, now())
                ON CONFLICT (session_id) DO UPDATE
                SET summary = EXCLUDED.summary,
                    summarized_through = EXCLUDED.summarized_through,
                    updated_at = now()
                """,
                session_id,
                state.summary,
                state.summarized_through,
            )

    # ---- facts ----------------------------------------------------------

    async def get_facts(self, user_id: str) -> dict[str, str]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch("SELECT key, value FROM facts WHERE user_id = $1 ORDER BY key", user_id)
        return {r["key"]: r["value"] for r in rows}

    async def upsert_fact(self, user_id: str, key: str, value: str) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO facts (user_id, key, value, updated_at) VALUES ($1, $2, $3, now())
                ON CONFLICT (user_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()
                """,
                user_id,
                key,
                value,
            )

    async def delete_fact(self, user_id: str, key: str) -> bool:
        async with self.pool.acquire() as conn:
            status = await conn.execute("DELETE FROM facts WHERE user_id = $1 AND key = $2", user_id, key)
        return status.endswith(" 1")
