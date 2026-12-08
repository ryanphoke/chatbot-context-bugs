"""Context building: what the model actually sees on each turn.

    system prompt  = instructions + user facts (read fresh) + running summary
    messages       = last N messages that fit the token budget + the new user message

Anything that falls out of the window is folded into the running summary
BEFORE it disappears, so no turn is ever simply dropped.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from .config import Bug, Settings
from .memory import FactsReader, SessionHistoryCache
from .store import Message, Store, SummaryState

BASE_INSTRUCTIONS = (
    "You are a helpful assistant in an ongoing conversation. "
    "The facts in <user_facts> are the current, authoritative record for this user and "
    "override anything said earlier in the conversation. "
    "<conversation_summary> covers older turns that are no longer shown verbatim."
)


class LLM(Protocol):
    async def reply(self, system: str, messages: list[dict]) -> str: ...

    async def summarize(self, previous_summary: str, messages: list[Message]) -> str: ...


def estimate_tokens(text: str) -> int:
    """Cheap, deterministic token estimate (~4 chars/token plus per-message overhead).

    Good enough for budgeting a window; use the count_tokens endpoint if you
    need exact numbers.
    """
    return len(text) // 4 + 4


def window_tokens(messages: list[Message]) -> int:
    return sum(estimate_tokens(m.content) for m in messages)


def select_window(
    unsummarized: list[Message],
    recent_messages: int,
    token_budget: int,
    *,
    trim_newest: bool = False,
) -> tuple[list[Message], list[Message]]:
    """Split the not-yet-summarized history into (window, overflow).

    window   : the newest messages, sent verbatim. Starts on a user message.
    overflow : everything older than the window; must be summarized.
    """
    window = unsummarized[-recent_messages:] if recent_messages > 0 else []

    def drop_leading_assistant(w: list[Message]) -> list[Message]:
        while w and w[0].role != "user":
            w = w[1:]
        return w

    window = drop_leading_assistant(window)

    while window and window_tokens(window) > token_budget:
        if trim_newest:
            # BUG: slicing from the wrong end. Drops the newest exchange and
            # keeps the oldest. Context "makes room" by throwing away the turns
            # the user is actually talking about.
            window = window[:-2]
        else:
            window = drop_leading_assistant(window[1:])

    if window:
        overflow = [m for m in unsummarized if m.id < window[0].id]
    else:
        overflow = list(unsummarized)
    return window, overflow


def format_facts(facts: dict[str, str]) -> str:
    if not facts:
        return "(none recorded)"
    return "\n".join(f"- {key}: {value}" for key, value in sorted(facts.items()))


def build_system_prompt(facts: dict[str, str], summary: str) -> str:
    parts = [BASE_INSTRUCTIONS, f"<user_facts>\n{format_facts(facts)}\n</user_facts>"]
    if summary:
        parts.append(f"<conversation_summary>\n{summary}\n</conversation_summary>")
    return "\n\n".join(parts)


@dataclass
class WorkingMemory:
    """Scratch state assembled for ONE turn of ONE user.

    The correct code makes a fresh one per request. The SHARED_MEMORY bug
    keeps a single instance on the app (the "create the agent once at
    startup" pattern), so facts merged in for one user stay there for the next.
    """

    facts: dict[str, str] = field(default_factory=dict)

    def load_facts(self, facts: dict[str, str]) -> None:
        self.facts.update(facts)


@dataclass
class BuiltContext:
    system: str
    messages: list[dict]
    window_ids: list[int]
    summary: SummaryState
    facts: dict[str, str]

    @property
    def estimated_tokens(self) -> int:
        return estimate_tokens(self.system) + sum(estimate_tokens(m["content"]) for m in self.messages)


class ContextBuilder:
    def __init__(
        self,
        settings: Settings,
        store: Store,
        llm: LLM,
        history: SessionHistoryCache,
        facts: FactsReader,
    ):
        self.settings = settings
        self.store = store
        self.llm = llm
        self.history = history
        self.facts = facts

    async def build(
        self, session_id: str, user_id: str, new_user_text: str, memory: WorkingMemory
    ) -> BuiltContext:
        s = self.settings

        # 1. Facts: read on every turn so edits made anywhere show up immediately.
        memory.load_facts(await self.facts.get(user_id))

        # 2. History not yet covered by the running summary.
        history = await self.history.get(session_id)
        state = await self.store.get_summary(session_id)
        unsummarized = [m for m in history if m.id > state.summarized_through]

        # 3. Newest messages that fit; everything older goes to the summary.
        window, overflow = select_window(
            unsummarized,
            s.recent_messages,
            s.history_token_budget,
            trim_newest=s.has(Bug.TRIM_NEWEST),
        )

        # 4. Fold the overflow into the running summary before it leaves the window.
        if overflow:
            new_summary = await self.llm.summarize(state.summary, overflow)
            if s.has(Bug.SUMMARY_GAP):
                # BUG: "we've processed everything up to the newest message".
                # Only `overflow` was summarized; the messages still in the
                # window are now marked as summarized too, so on the next turn
                # they're excluded from the window AND absent from the summary.
                through = unsummarized[-1].id
            else:
                through = overflow[-1].id
            state = SummaryState(new_summary, through)
            await self.store.save_summary(session_id, state)

        messages = [{"role": m.role, "content": m.content} for m in window]
        messages.append({"role": "user", "content": new_user_text})

        return BuiltContext(
            system=build_system_prompt(memory.facts, state.summary),
            messages=messages,
            window_ids=[m.id for m in window],
            summary=state,
            facts=dict(memory.facts),
        )
