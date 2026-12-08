"""Each LangGraph bug: the correct graph passes the check, the buggy one fails it.

pip install -r requirements-langgraph.txt
pytest examples/langgraph
"""

from __future__ import annotations

import pytest

pytest.importorskip("langgraph")

from lg_chatbot import Bugs, InvalidRequest, build, chat


def trimming_keeps_the_newest_turns(bugs: Bugs) -> str | None:
    app, model = build(bugs, max_messages=4)
    for i in range(1, 5):
        chat(app, bugs, "u1", "s1", f"[turn-{i}] some detail")
    chat(app, bugs, "u1", "s1", "What did I just say?")
    sent = " ".join(str(m.content) for m in model.calls[-1])
    if "What did I just say?" not in sent:
        return "the user's new question was trimmed away; the model was sent only the oldest turns"
    if "[turn-4]" not in sent:
        return "the previous turn (turn-4) was trimmed away; the oldest turns were kept"
    return None


def trimming_never_splits_a_tool_call(bugs: Bugs) -> str | None:
    app, _ = build(bugs, max_messages=5)
    chat(app, bugs, "u1", "s1", "Please look up order 4417.")  # human, AI tool call, tool result, AI answer
    chat(app, bugs, "u1", "s1", "Thanks.")
    try:
        chat(app, bugs, "u1", "s1", "When will it arrive?")
    except InvalidRequest as exc:
        return f"the request was rejected: {exc}"
    return None


def users_never_share_a_thread(bugs: Bugs) -> str | None:
    app, model = build(bugs)
    chat(app, bugs, "alice", "a1", "My address is 12 Rua das Flores, Lisbon.")
    chat(app, bugs, "bob", "b1", "What's my address?")
    bob_sees = " ".join(str(m.content) for m in model.calls[-1])
    if "Rua das Flores" in bob_sees:
        return "Bob's request contained Alice's address"
    return None


CASES = [
    ("trim_first", trimming_keeps_the_newest_turns),
    ("no_start_on", trimming_never_splits_a_tool_call),
    ("shared_thread", users_never_share_a_thread),
]


@pytest.mark.parametrize(("bug", "check"), CASES, ids=[c[0] for c in CASES])
def test_correct_graph_passes(bug, check):
    assert check(Bugs()) is None


@pytest.mark.parametrize(("bug", "check"), CASES, ids=[c[0] for c in CASES])
def test_bug_is_caught(bug, check):
    problem = check(Bugs(**{bug: True}))
    assert problem is not None, f"the check did not notice the {bug} bug"
    print(f"{bug}: {problem}")
