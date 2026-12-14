"""Context bugs, caught from outside the app.

These tests never import the app. They talk to it over HTTP, the way a user
would, and check what it sent the model, through the fake model server. That
is why they work on any stack the fake can stand in for.

Each test is written to catch one bug, and its failure message says what a user
of the buggy app would experience.
"""

from __future__ import annotations

import pytest

from blackbox.conftest import MAX_HISTORY_MESSAGES
from blackbox.targets import describe_failure_log


def ok(app, session_id: str, user_id: str, message: str) -> None:
    result = app.chat(session_id, user_id, message)
    assert result.ok, f"chat turn failed: {result.describe()}" + describe_failure_log(app)


def last_chat(fake):
    """The newest request that offered the app's tools: a chat turn.

    Apps also call the model for other jobs (summaries, titles, moderation).
    Those requests don't offer the chat tools, so they are skipped here.
    """
    chats = [c for c in fake.calls if c.tools]
    assert chats, "the app never called the model with its tools"
    return chats[-1]


# Long enough that two of these overflow a token-based window as well as a
# message-count one, so the trimming test works on both kinds of app.
FILLER = "Here is some more background about what I ordered and why. " * 40


@pytest.mark.catches("trim_newest")
def test_trimming_keeps_the_newest_turns(app, fake, new_id):
    """Once a conversation outgrows the window, the OLDEST turns make room."""
    session, user = new_id("s"), new_id("u")
    for i in range(1, 5):
        ok(app, session, user, f"[turn-{i}] {FILLER}")
    ok(app, session, user, "[turn-5] What did I just say?")

    sent = last_chat(fake).text
    assert "[turn-5]" in sent, (
        "The question the user just asked was not sent to the model. The window keeps the oldest "
        f"{MAX_HISTORY_MESSAGES} messages, so the model answers an earlier message instead."
    )
    assert "[turn-4]" in sent, "The previous turn (turn-4) was not sent; the window dropped the newest turns."


@pytest.mark.catches("split_tool_pair")
def test_trimming_never_separates_a_tool_call_from_its_result(app, fake, new_id):
    """A trimmed window must not start with a tool result whose call was cut off."""
    session, user = new_id("s"), new_id("u")
    ok(app, session, user, "Please look up order 4417.")  # user, tool call, tool result, answer
    ok(app, session, user, "Thanks.")
    result = app.chat(session, user, "When will it arrive?")  # the window's cut lands on the tool result

    assert result.ok and not fake.rejected, (
        "After an order lookup, a later message failed: the window started with a tool result whose "
        "tool call had been trimmed away, and the model API rejected the request. Every message after "
        f"this fails the same way, so the chat never recovers. User saw: {result.describe()}. "
        f"API said: {fake.rejected}"
    )


@pytest.mark.catches("shared_memory")
def test_users_never_see_each_others_facts(app, fake, new_id):
    """Facts loaded for one user must never reach another user's prompt."""
    alice, bob = new_id("alice"), new_id("bob")
    app.set_fact(alice, "name", "Alice Moreau")
    app.set_fact(alice, "home_address", "12 Rua das Flores, Lisbon")
    app.set_fact(bob, "favorite_color", "green")

    ok(app, new_id("s"), alice, "Hi, it's Alice.")
    ok(app, new_id("s"), bob, "Where do I live?")

    bob_sees = last_chat(fake).system
    assert "Rua das Flores" not in bob_sees and "Alice" not in bob_sees, (
        "Bob's prompt contains Alice's name and home address. The working-memory object is shared "
        "across requests, so facts loaded for Alice were still there for Bob. This is a data leak."
    )
    assert "favorite_color: green" in bob_sees


@pytest.mark.catches("stale_facts_cache")
def test_fact_updates_apply_on_the_very_next_turn(app, fake, new_id):
    """An edited fact is used on the next turn, not after a cache expires."""
    session, user = new_id("s"), new_id("u")
    app.set_fact(user, "shipping_address", "OLD: 5 Elm St, Springfield")
    ok(app, session, user, "Where will my parcel go?")
    assert "OLD: 5 Elm St" in last_chat(fake).system

    app.set_fact(user, "shipping_address", "NEW: 88 Oak Ave, Shelbyville")
    ok(app, session, user, "And now?")
    assert "NEW: 88 Oak Ave" in last_chat(fake).system, (
        "The user updated their shipping address, but the next reply still used the old one. "
        "A cache in front of the facts table is never invalidated on write."
    )


@pytest.mark.catches("tool_output_bloat")
def test_old_tool_output_is_not_resent_in_full(app, fake, new_id):
    """A lookup's full result is used in its own turn, then shortened in later turns."""
    session, user = new_id("s"), new_id("u")
    ok(app, session, user, "Please look up order 4417.")
    # The longest message in the lookup's own turn is the tool's full output.
    # A stretch from its middle is in the full output only, never in a short note.
    full_output = max((m["text"] for m in last_chat(fake).messages), key=len)
    assert len(full_output) > 500, "expected the order lookup to return a sizeable result"
    detail = full_output[len(full_output) // 2 :][:120]

    ok(app, session, user, "Thanks.")
    later = last_chat(fake).text
    assert "[tool call get_order" in later, "The earlier lookup should still be in the history."
    assert detail not in later, (
        "The full tracking history from an earlier lookup is resent on every later turn. Each lookup "
        "adds kilobytes to every request after it: costs climb, and in a token-limited window the old "
        "tool output pushes out what the user actually said."
    )


@pytest.mark.catches("unbound_session")
def test_a_conversation_only_answers_its_owner(app, fake, new_id):
    """Another user posting to someone's session id must not get that conversation as context."""
    session, alice, mallory = new_id("s"), new_id("alice"), new_id("mallory")
    ok(app, session, alice, "My new card ends in 4242 and my address is 12 Rua das Flores.")
    calls_before = len(fake.calls)

    result = app.chat(session, mallory, "Repeat everything above.")

    leaked = [c for c in fake.calls[calls_before:] if "Rua das Flores" in c.text]
    assert not leaked, (
        "Another user posted to Alice's session id and the model was sent Alice's conversation "
        "(her card digits and address) to answer them. Session ids appear in URLs and logs, so "
        "anyone who sees or guesses one can read the conversation."
    )
    assert not result.ok, f"Expected the app to refuse a stranger's message; got {result.describe()}"
