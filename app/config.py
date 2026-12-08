"""Runtime settings and the bug-zoo switches.

Every bug in the zoo is OFF by default. Turn one or more on with the
BUG_MODES environment variable (comma separated), e.g.

    BUG_MODES=trim_newest,stale_facts_cache uvicorn app.main:app

or by passing ``Settings(bugs=...)`` to ``create_app`` (which is what the
tests do).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import StrEnum


class Bug(StrEnum):
    TRIM_NEWEST = "trim_newest"
    """Over budget, the context builder drops the NEWEST turns instead of the oldest."""

    STALE_SESSION_CACHE = "stale_session_cache"
    """Per-process history cache is trusted without checking the DB for newer turns."""

    WRITE_READ_RACE = "write_read_race"
    """The turn is persisted fire-and-forget, so the next request can read before it lands."""

    SHARED_MEMORY = "shared_memory"
    """One 'working memory' object is shared by every request, so users' facts bleed together."""

    STALE_FACTS_CACHE = "stale_facts_cache"
    """Facts are cached in-process with a TTL instead of being read from the DB every turn."""

    SUMMARY_GAP = "summary_gap"
    """The summary watermark jumps past turns that were never actually summarized."""

    CONCURRENT_TURNS = "concurrent_turns"
    """Two messages sent to one session at once are answered in parallel, each blind to the other."""

    SPLIT_TOOL_PAIR = "split_tool_pair"
    """Trimming starts the window on a tool_result whose tool_use was cut off; the API rejects it."""

    TOOL_OUTPUT_BLOAT = "tool_output_bloat"
    """Old tool results stay in history verbatim and push the user's own words out of the window."""


def parse_bugs(raw: str | None) -> frozenset[Bug]:
    if not raw:
        return frozenset()
    names = [part.strip() for part in raw.split(",") if part.strip()]
    if names == ["all"]:
        return frozenset(Bug)
    return frozenset(Bug(name) for name in names)


@dataclass(frozen=True)
class Settings:
    database_url: str = "postgresql://postgres:postgres@localhost:5434/agent_demo"
    model: str = "claude-opus-5-5"

    # Context building
    recent_messages: int = 10
    """How many of the most recent messages (user + assistant) are sent verbatim."""
    history_token_budget: int = 2000
    """Token budget for the verbatim message window (summary and facts are budgeted separately)."""

    # Simulated latency for a DB write, in seconds. 0 in production; the race
    # test raises it so the window between "write started" and "write visible"
    # is wide enough to hit deterministically.
    write_latency_s: float = 0.0

    # Only used when STALE_FACTS_CACHE is on: how long the buggy cache trusts itself.
    facts_cache_ttl_s: float = 300.0

    bugs: frozenset[Bug] = field(default_factory=frozenset)

    def has(self, bug: Bug) -> bool:
        return bug in self.bugs

    @classmethod
    def from_env(cls) -> Settings:
        defaults = cls()
        return cls(
            database_url=os.getenv("DATABASE_URL", defaults.database_url),
            model=os.getenv("CLAUDE_MODEL", defaults.model),
            recent_messages=int(os.getenv("RECENT_MESSAGES", defaults.recent_messages)),
            history_token_budget=int(os.getenv("HISTORY_TOKEN_BUDGET", defaults.history_token_budget)),
            bugs=parse_bugs(os.getenv("BUG_MODES")),
        )
