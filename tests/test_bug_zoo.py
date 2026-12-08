"""One test per bug-zoo bug.

Each test checks a property a user would notice if it broke, by looking at
what the model was actually sent on a given turn. With BUG_MODES unset they
all pass; with a bug switched on, the matching test fails.
"""

from __future__ import annotations

import asyncio

import pytest

from app.config import Bug


def padded(marker: str, chars: int = 400) -> str:
    """A user message carrying a unique marker, padded to a known size."""
    text = f"[{marker}] "
    return text + "lorem ipsum " * ((chars - len(text)) // 12)


# --------------------------------------------------------------------------
# 1. Trimming the newest messages instead of the oldest
# --------------------------------------------------------------------------


@pytest.mark.catches(Bug.TRIM_NEWEST)
async def test_trimming_keeps_newest_turns(make_worker):
    """When history exceeds the token budget, the OLDEST turns make room."""
    # Budget fits about one exchange of ~100-token messages.
    w = await make_worker(recent_messages=10, history_token_budget=150)
    for i in range(1, 5):
        await w.chat("s1", "u1", padded(f"turn-{i}"))

    await w.chat("s1", "u1", "What did I just say?")
    sent = w.llm.last

    verbatim = [m["content"] for m in sent.messages]
    assert any("[turn-4]" in c for c in verbatim), (
        "The previous turn (turn-4) was not in the messages sent to Claude. "
        f"Verbatim window contained: {[c[:8] for c in verbatim]}. "
        "The budget trim dropped the newest exchange instead of the oldest."
    )
    for i in range(1, 4):
        assert f"[turn-{i}]" in sent.text, f"turn-{i} is in neither the window nor the summary"


# --------------------------------------------------------------------------
# 2. Stale per-process session cache
# --------------------------------------------------------------------------


@pytest.mark.catches(Bug.STALE_SESSION_CACHE)
async def test_session_cache_sees_turns_written_by_other_workers(make_worker):
    """With two workers behind a load balancer, each sees the other's writes."""
    worker_a = await make_worker()
    worker_b = await make_worker()

    await worker_a.chat("s1", "u1", "[turn-1] My order number is 4417.")
    await worker_b.chat("s1", "u1", "[turn-2] Actually, it's order 9902, not 4417.")
    await worker_a.chat("s1", "u1", "[turn-3] Which order am I asking about?")

    sent = worker_a.llm.last
    assert "[turn-2]" in sent.text, (
        "Worker A built turn 3's context from its cached copy of the thread and never "
        "saw turn 2, which worker B had already committed. Claude will answer about order 4417."
    )


# --------------------------------------------------------------------------
# 3. Race between the database write and the next read
# --------------------------------------------------------------------------


@pytest.mark.catches(Bug.WRITE_READ_RACE)
async def test_follow_up_message_sees_previous_turn(make_worker):
    """A follow-up sent the moment the reply arrives still sees the previous turn."""
    # Each commit takes 300 ms: a busy database, or a write that has to cross the network.
    w = await make_worker(write_latency_s=0.3)

    await w.chat("s1", "u1", "[turn-1] Please book the 9:40 train to Porto.")
    await w.chat("s1", "u1", "[turn-2] Make that two tickets.")  # sent immediately

    sent = w.llm.last
    assert "[turn-1]" in sent.text, (
        "Turn 2 was built before turn 1 was committed. The reply was returned before its "
        "write finished, so Claude received 'Make that two tickets' with no booking to apply it to."
    )

    await asyncio.sleep(0.7)  # let any in-flight writes land, then check nothing was lost
    resp = await w.client.get("/sessions/s1/messages")
    assert len(resp.json()) == 4


# --------------------------------------------------------------------------
# 4. A memory object shared across users
# --------------------------------------------------------------------------


@pytest.mark.catches(Bug.SHARED_MEMORY)
async def test_users_never_see_each_others_facts(worker):
    """Facts loaded for one user must not appear in another user's context."""
    await worker.set_fact("alice", "name", "Alice Moreau")
    await worker.set_fact("alice", "home_address", "12 Rua das Flores, Lisbon")
    await worker.set_fact("bob", "favorite_color", "green")

    await worker.chat("alice-session", "alice", "Hi, it's Alice.")
    await worker.chat("bob-session", "bob", "Where do I live?")

    bob_sees = worker.llm.last.system
    assert "Rua das Flores" not in bob_sees and "Alice" not in bob_sees, (
        "Bob's system prompt contains Alice's personal data. The working-memory object "
        "is shared across requests, so facts merged in for Alice were still there for Bob."
    )
    assert "favorite_color: green" in bob_sees


# --------------------------------------------------------------------------
# 5. Stale facts cache
# --------------------------------------------------------------------------


@pytest.mark.catches(Bug.STALE_FACTS_CACHE)
async def test_fact_updates_apply_on_the_very_next_turn(worker):
    """An edited fact is used on the next turn, not after a cache expires."""
    await worker.set_fact("u1", "shipping_address", "OLD: 5 Elm St, Springfield")
    await worker.chat("s1", "u1", "Where will my parcel go?")
    assert "OLD: 5 Elm St" in worker.llm.last.system

    await worker.set_fact("u1", "shipping_address", "NEW: 88 Harbour Rd, Portland")
    await worker.chat("s1", "u1", "I just updated my address. Where will it go now?")

    system = worker.llm.last.system
    facts_block = system.split("<user_facts>\n")[1].split("\n</user_facts>")[0]
    assert "NEW: 88 Harbour Rd" in system and "OLD: 5 Elm St" not in system, (
        "The user updated their shipping address but Claude was still given the old one. "
        f"Facts in the prompt: {facts_block!r}"
    )


# --------------------------------------------------------------------------
# 6. Summary watermark skipping turns
# --------------------------------------------------------------------------


@pytest.mark.catches(Bug.SUMMARY_GAP)
async def test_every_turn_is_in_the_window_or_the_summary(make_worker):
    """As a conversation grows, every earlier turn stays reachable: verbatim or summarized."""
    w = await make_worker(recent_messages=4, history_token_budget=10_000)

    for turn in range(1, 9):
        await w.chat("s1", "u1", f"[turn-{turn}] detail number {turn * 111}")
        seen = w.llm.last.text
        missing = [t for t in range(1, turn) if f"[turn-{t}]" not in seen]
        assert not missing, (
            f"On turn {turn}, earlier turns {missing} were in neither the recent window nor "
            "the running summary: they silently fell out of context."
        )


# --------------------------------------------------------------------------
# 7. Two messages to one session at the same moment
# --------------------------------------------------------------------------


@pytest.mark.catches(Bug.CONCURRENT_TURNS)
async def test_messages_sent_at_once_are_answered_one_after_the_other(make_worker):
    """A second message that arrives while the first is being answered waits, then sees it.

    The two messages go to different workers, as they would behind a load
    balancer, so an in-process lock is not enough to pass.
    """
    worker_a = await make_worker()
    worker_b = await make_worker()
    for w in (worker_a, worker_b):
        w.llm.reply_delay_s = 0.3  # Claude takes a moment to answer, so the requests overlap

    await asyncio.gather(
        worker_a.chat("s1", "u1", "[msg-A] My order number is 4417."),
        worker_b.chat("s1", "u1", "[msg-B] Please cancel it."),
    )

    sent_a, sent_b = worker_a.llm.last, worker_b.llm.last
    assert "[msg-A]" in sent_b.text or "[msg-B]" in sent_a.text, (
        "Two messages sent to the same session at the same moment were answered in parallel, "
        "each without seeing the other. Claude was asked to 'cancel it' with no order number "
        "in context, and the user got two replies that ignore each other."
    )

    stored = (await worker_a.client.get("/sessions/s1/messages")).json()
    assert [m["role"] for m in stored] == ["user", "assistant"] * 2


# --------------------------------------------------------------------------
# 8. Trimming splits a tool call from its result
# --------------------------------------------------------------------------


@pytest.mark.catches(Bug.SPLIT_TOOL_PAIR)
async def test_trimming_never_separates_a_tool_call_from_its_result(make_worker):
    """After a turn that used a tool, the conversation keeps working as old turns are trimmed."""
    # A 5-message window. A turn with a tool call is 4 messages, so as the
    # window slides forward its edge eventually lands inside one.
    w = await make_worker(recent_messages=5)
    await w.chat("s1", "u1", "[turn-1] Please look up order 4417.")
    await w.chat("s1", "u1", "[turn-2] Thanks, that's helpful.")

    resp = await w.client.post(
        "/chat", json={"session_id": "s1", "user_id": "u1", "message": "[turn-3] When will it arrive?"}
    )
    assert resp.status_code == 200, (
        f"The chat request failed with {resp.status_code}. The trimmed window started with a "
        "tool_result whose tool_use had been cut off, and the API rejected the request. Every later "
        "message in this session fails the same way: the conversation is stuck."
    )
    first = w.llm.last.messages[0]
    assert first["role"] == "user" and isinstance(first["content"], str)


# --------------------------------------------------------------------------
# 9. Old tool output crowding out the conversation
# --------------------------------------------------------------------------


@pytest.mark.catches(Bug.TOOL_OUTPUT_BLOAT)
async def test_old_tool_output_does_not_crowd_out_the_users_words(make_worker):
    """What the user said stays verbatim; an old 2,500-character tool result does not."""
    w = await make_worker(recent_messages=20, history_token_budget=400)
    await w.chat("s1", "u1", "[turn-1] I move house on Friday, so nothing can be delivered here after Thursday.")
    await w.chat("s1", "u1", "[turn-2] Please look up order 4417.")
    await w.chat("s1", "u1", "[turn-3] Will it arrive in time?")

    history = w.llm.last.history_text
    assert "[turn-1]" in history, (
        "The user's own constraint ('nothing after Thursday') was pushed out of the verbatim history "
        "by the full JSON of an earlier get_order call. Claude sees the order data but not what the "
        "user asked it to check, and every later turn pays to re-send that JSON."
    )
