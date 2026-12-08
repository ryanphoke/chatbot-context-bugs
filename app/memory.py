"""In-process caches in front of the database, with their bug-zoo variants."""

from __future__ import annotations

import time

from .store import Message, Store


class SessionHistoryCache:
    """Per-process cache of a thread's messages.

    Correct behaviour:
      * every read checks the thread's version in the DB (message count and
        newest id: one cheap indexed query) and reloads if anything changed,
        including writes made by OTHER processes/workers;
      * a write from this process invalidates the entry.

    STALE_SESSION_CACHE bug:
      * a cached entry is trusted forever, and this process's own writes are
        appended to it ("write-through"). It looks right in a single-process
        dev server and breaks as soon as there are two workers.
    """

    def __init__(self, store: Store, *, trust_blindly: bool = False):
        self.store = store
        self.trust_blindly = trust_blindly
        self._entries: dict[str, list[Message]] = {}

    async def get(self, session_id: str) -> list[Message]:
        cached = self._entries.get(session_id)
        if cached is not None:
            if self.trust_blindly:
                # BUG: the cached copy is never checked against the DB, so turns
                # committed by another worker are invisible to this one.
                return list(cached)
            if await self._version(session_id) == (len(cached), cached[-1].id if cached else 0):
                return list(cached)
        fresh = await self.store.list_messages(session_id)
        self._entries[session_id] = fresh
        return list(fresh)

    def on_write(self, session_id: str, new_messages: list[Message]) -> None:
        if self.trust_blindly:
            if session_id in self._entries:
                # BUG: "write-through" of only this process's own writes.
                self._entries[session_id] = self._entries[session_id] + new_messages
        else:
            self._entries.pop(session_id, None)

    async def _version(self, session_id: str) -> tuple[int, int]:
        # Count AND max id: ids come from a sequence and are assigned at insert,
        # not at commit, so a late-committing transaction can add a message with
        # an id lower than the current max. Max id alone would miss it.
        async with self.store.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT COUNT(*) AS n, COALESCE(MAX(id), 0) AS max_id FROM messages WHERE session_id = $1",
                session_id,
            )
        return int(row["n"]), int(row["max_id"])


class FactsReader:
    """Reads a user's facts.

    Correct behaviour: straight from the DB on every turn (it's one indexed
    query; the facts table is small and the freshness matters).

    STALE_FACTS_CACHE bug: an in-process TTL cache. Fine for the facts this
    process wrote itself if it remembers to invalidate, wrong for anything
    written by an admin tool, a sync job, or another worker.
    """

    def __init__(self, store: Store, *, cache_ttl_s: float | None = None):
        self.store = store
        self.cache_ttl_s = cache_ttl_s
        self._entries: dict[str, tuple[float, dict[str, str]]] = {}

    async def get(self, user_id: str) -> dict[str, str]:
        if self.cache_ttl_s is None:
            return await self.store.get_facts(user_id)
        # BUG: TTL cache with no invalidation. Edits made through the API, an
        # admin tool, a sync job or another worker are ignored until it expires.
        hit = self._entries.get(user_id)
        if hit and time.monotonic() - hit[0] < self.cache_ttl_s:
            return dict(hit[1])
        facts = await self.store.get_facts(user_id)
        self._entries[user_id] = (time.monotonic(), facts)
        return dict(facts)
