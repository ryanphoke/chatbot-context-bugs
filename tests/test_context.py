"""Unit tests for window selection (no database)."""

from app.context import build_system_prompt, estimate_tokens, select_window, window_tokens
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
