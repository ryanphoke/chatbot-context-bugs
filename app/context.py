"""Context building: what the model actually sees on each turn.

    system prompt  = instructions + user facts (read fresh) + running summary
    messages       = last N messages that fit the token budget + the new user message

Anything that falls out of the window is folded into the running summary
BEFORE it disappears, so no turn is ever simply dropped.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from .config import Bug, Settings
from .memory import FactsReader, SessionHistoryCache
from .store import Message, Store, SummaryState

BASE_INSTRUCTIONS = (
    "You are a helpful customer-support assistant in an ongoing conversation. "
    "The facts in <user_facts> are the current, authoritative record for this user and "
    "override anything said earlier in the conversation. "
    "<conversation_summary> covers older turns that are no longer shown verbatim. "
    "Tool results from earlier turns may be shortened in the history; call the tool again "
    "if you need their details."
)


@dataclass
class LLMTurn:
    """One model response: API-shaped content blocks plus why it stopped."""

    content: list[dict]
    stop_reason: str

    @property
    def text(self) -> str:
        return "".join(b.get("text", "") for b in self.content if b.get("type") == "text").strip()

    @property
    def tool_uses(self) -> list[dict]:
        return [b for b in self.content if b.get("type") == "tool_use"]


class LLM(Protocol):
    async def reply(self, system: str, messages: list[dict], tools: list[dict]) -> LLMTurn: ...

    async def summarize(self, previous_summary: str, messages: list[Message]) -> str: ...


def estimate_tokens(text: str) -> int:
    """Cheap, deterministic token estimate (~4 chars/token plus per-message overhead).

    Good enough for budgeting a window; use the count_tokens endpoint if you
    need exact numbers.
    """
    return len(text) // 4 + 4


def api_message_tokens(message: dict) -> int:
    content = message["content"]
    return estimate_tokens(content if isinstance(content, str) else json.dumps(content))


def compact_tool_result(block: dict) -> dict:
    """Replace an old tool result with a short stub. The tool_use/tool_result pair stays intact."""
    content = block.get("content")
    size = len(content) if isinstance(content, str) else len(json.dumps(content))
    stub = dict(block)
    stub["content"] = (
        f"[Result from an earlier turn, removed from the history to save context ({size:,} characters). "
        "Call the tool again if you need its details.]"
    )
    return stub


def to_api_message(m: Message, *, compact_tool_results: bool) -> dict:
    if not m.blocks:
        return {"role": m.role, "content": m.content}
    blocks = m.blocks
    if compact_tool_results and m.kind == "tool_result":
        blocks = [compact_tool_result(b) for b in blocks]
    return {"role": m.role, "content": blocks}


def _text_tokens(m: Message) -> int:
    return estimate_tokens(m.content)


def window_tokens(messages: list[Message], cost: Callable[[Message], int] = _text_tokens) -> int:
    return sum(cost(m) for m in messages)


def select_window(
    unsummarized: list[Message],
    recent_messages: int,
    token_budget: int,
    *,
    cost: Callable[[Message], int] = _text_tokens,
    trim_newest: bool = False,
    split_tool_pairs: bool = False,
) -> tuple[list[Message], list[Message]]:
    """Split the not-yet-summarized history into (window, overflow).

    window   : the newest messages, sent verbatim. Starts on a message the
               user typed, so a tool call and its result are never separated.
    overflow : everything older than the window; must be summarized.
    """
    window = unsummarized[-recent_messages:] if recent_messages > 0 else []

    def starts_a_turn(m: Message) -> bool:
        if split_tool_pairs:
            # BUG: "the window must start with a user message", checked by role
            # only. A tool_result is also a user-role message, so the window can
            # start with a result whose tool_use was trimmed off. The API
            # rejects that request, and every later one in the session.
            return m.role == "user"
        return m.role == "user" and m.kind == "text"

    def align(w: list[Message]) -> list[Message]:
        while w and not starts_a_turn(w[0]):
            w = w[1:]
        return w

    window = align(window)

    while window and window_tokens(window, cost) > token_budget:
        if trim_newest:
            # BUG: slicing from the wrong end. Drops the newest exchange and
            # keeps the oldest. Context "makes room" by throwing away the turns
            # the user is actually talking about.
            window = window[:-2]
        else:
            window = align(window[1:])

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
        return estimate_tokens(self.system) + sum(api_message_tokens(m) for m in self.messages)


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

    async def build(self, session_id: str, user_id: str, new_user_text: str, memory: WorkingMemory) -> BuiltContext:
        s = self.settings
        # Results of tool calls from earlier turns are sent as short stubs. The
        # answer that used them is still in the history, and the tool can be
        # called again for fresh data. (The API's context editing feature,
        # clear_tool_uses, does the same thing server-side.)
        compact = not s.has(Bug.TOOL_OUTPUT_BLOAT)

        # 1. Facts: read on every turn so edits made anywhere show up immediately.
        memory.load_facts(await self.facts.get(user_id))

        # 2. History not yet covered by the running summary.
        history = await self.history.get(session_id)
        state = await self.store.get_summary(session_id)
        unsummarized = [m for m in history if m.id > state.summarized_through]

        # 3. Newest messages that fit, measured as they will be sent; everything
        #    older goes to the summary.
        window, overflow = select_window(
            unsummarized,
            s.recent_messages,
            s.history_token_budget,
            cost=lambda m: api_message_tokens(to_api_message(m, compact_tool_results=compact)),
            trim_newest=s.has(Bug.TRIM_NEWEST),
            split_tool_pairs=s.has(Bug.SPLIT_TOOL_PAIR),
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

        messages = [to_api_message(m, compact_tool_results=compact) for m in window]
        messages.append({"role": "user", "content": new_user_text})

        return BuiltContext(
            system=build_system_prompt(memory.facts, state.summary),
            messages=messages,
            window_ids=[m.id for m in window],
            summary=state,
            facts=dict(memory.facts),
        )
