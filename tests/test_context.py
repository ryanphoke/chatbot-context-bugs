"""Unit tests for window selection (no database)."""

from app.context import build_system_prompt, estimate_tokens, select_window, to_api_message, window_tokens
from app.store import Message


def conversation(n_pairs: int, chars: int = 40) -> list[Message]:
    msgs, next_id = [], 1
    for i in range(n_pairs):
        msgs.append(Message(next_id, "user", f"u{i} " + "x" * chars))
        msgs.append(Message(next_id + 1, "assistant", f"a{i} " + "y" * chars))
        next_id += 2
    return msgs


def test_window_is_last_n_messages_when_under_budget():
    msgs = conversation(5)
    window, overflow = select_window(msgs, recent_messages=4, token_budget=10_000)
    assert [m.id for m in window] == [7, 8, 9, 10]
    assert [m.id for m in overflow] == [1, 2, 3, 4, 5, 6]


def test_window_never_starts_with_an_assistant_message():
    msgs = conversation(5)
    window, overflow = select_window(msgs, recent_messages=3, token_budget=10_000)
    assert window[0].role == "user"
    assert [m.id for m in window] == [9, 10]
    assert overflow[-1].id == 8


def test_window_and_overflow_partition_the_history():
    msgs = conversation(12, chars=200)
    window, overflow = select_window(msgs, recent_messages=10, token_budget=150)
    assert overflow + window == msgs
    assert window_tokens(window) <= 150


def test_over_budget_drops_oldest_first():
    msgs = conversation(6, chars=200)
    window, _ = select_window(msgs, recent_messages=10, token_budget=150)
    assert window and window[-1].id == msgs[-1].id


def test_trim_newest_bug_drops_the_newest():
    msgs = conversation(6, chars=200)
    window, _ = select_window(msgs, recent_messages=10, token_budget=150, trim_newest=True)
    assert window[-1].id != msgs[-1].id


def test_empty_history():
    assert select_window([], recent_messages=10, token_budget=100) == ([], [])


def test_system_prompt_contains_facts_and_summary():
    prompt = build_system_prompt({"name": "Ana", "plan": "pro"}, "Earlier: asked about refunds.")
    assert "- name: Ana" in prompt and "- plan: pro" in prompt
    assert "<conversation_summary>" in prompt and "refunds" in prompt


def test_system_prompt_without_summary_or_facts():
    prompt = build_system_prompt({}, "")
    assert "(none recorded)" in prompt and "</conversation_summary>" not in prompt


def test_estimate_tokens_grows_with_length():
    assert estimate_tokens("a" * 400) > estimate_tokens("a" * 40)


def tool_turn(start_id: int, order_id: str = "4417") -> list[Message]:
    """A turn that used a tool: user text, tool_use, tool_result, answer."""
    call = {"type": "tool_use", "id": f"toolu_{start_id}", "name": "get_order", "input": {"order_id": order_id}}
    result = {"type": "tool_result", "tool_use_id": f"toolu_{start_id}", "content": "{...order json...}"}
    return [
        Message(start_id, "user", f"look up order {order_id}"),
        Message(start_id + 1, "assistant", "[called get_order]", [call]),
        Message(start_id + 2, "user", "[tool result] {...}", [result]),
        Message(start_id + 3, "assistant", "It ships Friday."),
    ]


def test_window_never_starts_with_a_tool_result():
    msgs = [*tool_turn(1), Message(5, "user", "thanks"), Message(6, "assistant", "you're welcome")]
    window, overflow = select_window(msgs, recent_messages=5, token_budget=10_000)
    assert window[0].kind == "text" and window[0].role == "user"
    assert [m.id for m in window] == [5, 6]
    assert overflow + window == msgs


def test_split_tool_pair_bug_starts_the_window_on_a_tool_result():
    msgs = [*tool_turn(1), Message(5, "user", "thanks"), Message(6, "assistant", "you're welcome")]
    window, _ = select_window(msgs, recent_messages=5, token_budget=10_000, split_tool_pairs=True)
    assert window[0].kind == "tool_result"


def test_compacted_tool_result_keeps_its_pairing():
    result = tool_turn(1)[2]
    api = to_api_message(result, compact_tool_results=True)
    (block,) = api["content"]
    assert block["tool_use_id"] == "toolu_1" and block["type"] == "tool_result"
    assert "removed from the history" in block["content"]
    assert to_api_message(result, compact_tool_results=False)["content"] == result.blocks
