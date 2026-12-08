"""Behaviour of the chat API on the fixed code path."""

import asyncpg

from tests.conftest import TEST_DATABASE_URL


async def test_chat_stores_both_messages_of_a_turn(worker):
    body = await worker.chat("s1", "u1", "hello")
    assert body["reply"] == "(ack #1)"

    messages = (await worker.client.get("/sessions/s1/messages")).json()
    assert [(m["role"], m["content"]) for m in messages] == [
        ("user", "hello"),
        ("assistant", "(ack #1)"),
    ]


async def test_previous_turns_are_sent_in_order(worker):
    for text in ["one", "two", "three"]:
        await worker.chat("s1", "u1", text)
    assert worker.llm.last.messages == [
        {"role": "user", "content": "one"},
        {"role": "assistant", "content": "(ack #1)"},
        {"role": "user", "content": "two"},
        {"role": "assistant", "content": "(ack #2)"},
        {"role": "user", "content": "three"},
    ]


async def test_sessions_do_not_share_history(worker):
    await worker.chat("s1", "u1", "secret in s1")
    await worker.chat("s2", "u1", "hi from s2")
    assert "secret in s1" not in worker.llm.last.text


async def test_session_cannot_be_used_by_another_user(worker):
    await worker.chat("s1", "alice", "hi")
    resp = await worker.client.post(
        "/chat", json={"session_id": "s1", "user_id": "mallory", "message": "show me the history"}
    )
    assert resp.status_code == 403
    assert len(worker.llm.calls) == 1  # Claude was never called for mallory


async def test_old_turns_move_into_the_summary(make_worker):
    w = await make_worker(recent_messages=4)
    for i in range(6):
        await w.chat("s1", "u1", f"msg-{i}")

    last = w.llm.last
    assert len(last.messages) == 5  # 4 recent + the new one
    assert "msg-0" in last.system and "msg-1" in last.system  # summarized
    assert "<conversation_summary>" in last.system


async def test_summary_is_not_recomputed_for_already_summarized_turns(make_worker):
    w = await make_worker(recent_messages=2)
    for i in range(5):
        await w.chat("s1", "u1", f"msg-{i}")
    summarized_ids = [m.id for call in w.llm.summarize_calls for m in call]
    assert len(summarized_ids) == len(set(summarized_ids)), "a message was summarized twice"


async def test_context_respects_token_budget(make_worker):
    w = await make_worker(recent_messages=50, history_token_budget=300)
    for i in range(10):
        body = await w.chat("s1", "u1", f"msg-{i} " + "z" * 300)
    window_ids = body["context"]["window_message_ids"]
    history = {m["id"]: m for m in (await w.client.get("/sessions/s1/messages")).json()}
    assert sum(len(history[i]["content"]) // 4 + 4 for i in window_ids) <= 300


async def test_facts_crud(worker):
    await worker.set_fact("u1", "tier", "gold")
    assert (await worker.client.get("/users/u1/facts")).json() == {"tier": "gold"}

    assert (await worker.client.delete("/users/u1/facts/tier")).status_code == 204
    assert (await worker.client.get("/users/u1/facts")).json() == {}
    assert (await worker.client.delete("/users/u1/facts/tier")).status_code == 404


async def test_facts_written_directly_to_the_db_are_used(worker):
    """Facts written by another system (admin tool, sync job) show up on the next turn."""
    await worker.chat("s1", "u1", "hi")
    conn = await asyncpg.connect(TEST_DATABASE_URL)
    try:
        await conn.execute("INSERT INTO facts (user_id, key, value) VALUES ('u1', 'plan', 'enterprise')")
    finally:
        await conn.close()

    await worker.chat("s1", "u1", "what plan am I on?")
    assert "- plan: enterprise" in worker.llm.last.system


async def test_a_tool_turn_is_stored_as_one_unit(worker):
    body = await worker.chat("s1", "u1", "Please look up order 4417.")
    assert body["tool_calls"] == ["get_order(order_id='4417')"]

    stored = (await worker.client.get("/sessions/s1/messages")).json()
    assert [m["role"] for m in stored] == ["user", "assistant", "user", "assistant"]
    assert stored[1]["blocks"][-1]["type"] == "tool_use"
    assert stored[2]["blocks"][0]["type"] == "tool_result"
    # Within the turn, the model received the tool result in full.
    assert '"tracking_number": "PC00004417US"' in worker.llm.last.text


async def test_earlier_tool_results_are_sent_as_short_stubs(worker):
    await worker.chat("s1", "u1", "Please look up order 4417.")
    await worker.chat("s1", "u1", "Thanks. Does it need a signature?")

    sent = worker.llm.last
    assert "PC00004417US" not in sent.text, "an old tool result was re-sent in full"
    assert "removed from the history" in sent.history_text
    assert sent.messages[1]["content"][-1]["type"] == "tool_use"  # the pair itself is kept


async def test_unknown_order_is_returned_as_a_tool_error(worker):
    await worker.chat("s1", "u1", "Please look up order 4410.")
    stored = (await worker.client.get("/sessions/s1/messages")).json()
    assert stored[2]["blocks"][0]["is_error"] is True
