"""The same context bugs, in a LangGraph agent.

A minimal LangGraph chatbot with one tool (get_order) and a checkpointer for
conversation memory. Three bugs that are easy to write in LangChain code can
be switched on, each a one-line difference from the correct version:

    trim_first       trim_messages(strategy="first") keeps the OLDEST messages
    no_start_on      trim_messages without start_on="human" can start the
                     window on a ToolMessage whose tool call was trimmed off
    shared_thread    a hard-coded thread_id (as in most tutorials) puts every
                     user in the same conversation

The model is a recording fake, so the example runs without an API key. Swap
in a real chat model (e.g. langchain_anthropic.ChatAnthropic) and the graph
is unchanged.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
    trim_messages,
)
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from pydantic import Field

from app.tools import run_tool

SYSTEM = "You are a helpful customer-support assistant. Use get_order for questions about an order."


@tool
def get_order(order_id: str) -> str:
    """Look up a customer's order by its order number (digits only)."""
    out = run_tool("get_order", {"order_id": order_id})
    return ("ERROR: " if out.is_error else "") + out.content


@dataclass(frozen=True)
class Bugs:
    trim_first: bool = False
    no_start_on: bool = False
    shared_thread: bool = False


class InvalidRequest(ValueError):
    """What the provider's API answers when tool messages don't pair up (an HTTP 400)."""


class RecordingChatModel(BaseChatModel):
    """Fake chat model: records every request, checks tool pairing like the real API,
    and calls get_order when asked to "look up order N"."""

    calls: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "recording-fake"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> RecordingChatModel:  # type: ignore[override]
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls.append(list(messages))
        n = len(self.calls)
        _validate(messages)
        last = messages[-1]
        match = re.search(r"look up order (\d+)", str(last.content), re.I) if isinstance(last, HumanMessage) else None
        if match:
            call = {"name": "get_order", "args": {"order_id": match.group(1)}, "id": f"call_{n}", "type": "tool_call"}
            reply = AIMessage(content="", tool_calls=[call])
        else:
            reply = AIMessage(content=f"(ack #{n})")
        return ChatResult(generations=[ChatGeneration(message=reply)])


def _validate(messages: list[BaseMessage]) -> None:
    convo = [m for m in messages if not isinstance(m, SystemMessage)]
    open_calls: set[str] = set()
    for i, m in enumerate(convo):
        if isinstance(m, ToolMessage):
            if m.tool_call_id not in open_calls:
                raise InvalidRequest(
                    f"messages.{i}: unexpected tool_use_id found in tool_result blocks: {m.tool_call_id}. "
                    "Each tool_result block must have a corresponding tool_use block in the previous message."
                )
            open_calls.discard(m.tool_call_id)
        else:
            open_calls = {c["id"] for c in m.tool_calls} if isinstance(m, AIMessage) else set()


def build(bugs: Bugs = Bugs(), *, max_messages: int = 6) -> tuple[Any, RecordingChatModel]:
    """Compile the graph. Returns (app, model) so tests can inspect what the model was sent."""
    model = RecordingChatModel()
    llm = model.bind_tools([get_order])

    def agent(state: MessagesState) -> dict:
        window = trim_messages(
            state["messages"],
            max_tokens=max_messages,
            token_counter=len,  # count messages: "keep the last N"
            # BUG (trim_first): "first" keeps the oldest messages and drops the newest.
            strategy="first" if bugs.trim_first else "last",
            # BUG (no_start_on): without start_on="human", the window can begin with a
            # ToolMessage whose AIMessage tool call was trimmed away. The API rejects it.
            # (LangChain only accepts start_on with strategy="last".)
            start_on=None if bugs.no_start_on or bugs.trim_first else "human",
        )
        return {"messages": [llm.invoke([SystemMessage(SYSTEM), *window])]}

    graph = StateGraph(MessagesState)
    graph.add_node("agent", agent)
    graph.add_node("tools", ToolNode([get_order]))
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", tools_condition)
    graph.add_edge("tools", "agent")
    return graph.compile(checkpointer=InMemorySaver()), model


def chat(app: Any, bugs: Bugs, user_id: str, session_id: str, text: str) -> str:
    # BUG (shared_thread): a constant thread_id, copied from a tutorial. Every
    # user and every session reads and writes the same checkpointed history.
    thread_id = "1" if bugs.shared_thread else f"{user_id}:{session_id}"
    result = app.invoke({"messages": [HumanMessage(text)]}, {"configurable": {"thread_id": thread_id}})
    return str(result["messages"][-1].content)
