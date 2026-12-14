# AI Chatbot Context & Memory: Common Bugs and How to Test for Them

[![CI](https://github.com/ryanphoke/chatbot-context-bugs/actions/workflows/ci.yml/badge.svg)](https://github.com/ryanphoke/chatbot-context-bugs/actions/workflows/ci.yml)

When users say a chat assistant "ignores what I just said", "forgot what we agreed", or "mentioned someone else's details", the model is rarely the problem. The usual cause is the code that decides **what the model is sent**. This project is a small, production-shaped chatbot and agent with nine of those bugs built in, each behind a switch, and a test that catches each one.

## Is your chatbot doing this?

| What users report | Likely cause | |
|---|---|---|
| *"I literally just told you that."* Long chats answer an older question. | Trimming drops the newest messages | [1](#1-trimming-the-newest-messages-instead-of-the-oldest-trim_newest) |
| It forgets the last message, then remembers it. Only in production. | A per-server cache of the conversation | [2](#2-stale-cache-of-session-state-stale_session_cache) |
| Quick follow-ups ("make that two") get confused answers. | Replying before the turn is saved | [3](#3-race-between-the-database-write-and-the-next-read-write_read_race) |
| The assistant used **someone else's** name or address. | Memory shared between users | [4](#4-a-memory-object-shared-across-users-shared_memory) |
| *"I updated my details, but it still uses the old ones."* | A cache in front of user data | [5](#5-stale-facts-cache-stale_facts_cache) |
| It remembers the start and the last message, but not the middle. | The summary skips turns | [6](#6-summary-watermark-skipping-turns-summary_gap) |
| Two quick messages get two replies that ignore each other. | No per-conversation lock | [7](#7-two-messages-to-one-session-at-the-same-moment-concurrent_turns) |
| After looking something up, every message errors and the chat never recovers. | Trimming splits a tool call from its result | [8](#8-trimming-splits-a-tool-call-from-its-result-split_tool_pair) |
| After a lookup it forgets what you said earlier, and costs per message jump. | Old tool output kept in full | [9](#9-old-tool-output-crowding-out-the-conversation-tool_output_bloat) |

**Need this for your own app?** I audit how chatbots and agents build their context, write tests like these against your stack (FastAPI, LangChain/LangGraph, Next.js and the Vercel AI SDK, or your own framework), and fix what they find.

## What's here

- **A FastAPI chat service** that stores every conversation in PostgreSQL, one thread per session.
- **Context building** that sends the last N messages within a token budget, plus a running summary of everything older.
- **A tool** (`get_order`) the assistant calls to look up orders, so the agent-specific bugs are real.
- **A `facts` table** the assistant reads on every turn, so an edit shows up on the very next reply.
- **A "bug zoo"**: nine real-world context bugs, each behind a switch (`BUG_MODES=...`).
- **Tests that catch each bug.** The fixed version passes all 45 tests (39 for the app, 6 for the LangGraph example). Turning on any bug makes its dedicated test fail, with a message that describes what the user would experience.
- **The same bugs in LangGraph** ([examples/langgraph](examples/langgraph)), for teams on LangChain.
- **Six bugs in TypeScript** ([examples/nextjs](examples/nextjs)): a streaming Next.js + Vercel AI SDK chatbot on OpenAI or Claude, caught by black-box tests that talk to it only over HTTP.
- **A fake model server** ([fake_llm](fake_llm)) that speaks the OpenAI and Anthropic APIs, records every request and rejects malformed ones the way the real APIs do. Any app, in any language, can point its SDK at it.
- **A real-model demo** that runs each scenario against Claude, fixed and buggy, and saves the transcripts.

Stack: FastAPI · PostgreSQL (asyncpg) · Claude API (`anthropic` SDK) · pytest · Docker · GitHub Actions. In tests, Claude is replaced by a fake that **records exactly what it was sent** and validates requests the way the API does, so the suite is fast, free and deterministic.

---

## Results

![Bug zoo results: each bug is caught by the test written for it](docs/bug-zoo-results.png)

`python scripts/bug_zoo.py --write` runs the full suite once with no bugs and once per bug, and CI runs it on every push (`python scripts/render_results_image.py` then redraws the image above):

<!-- results:start -->
| Test (bug it targets) | fixed | trim_newest | stale_session_cache | write_read_race | shared_memory | stale_facts_cache | summary_gap | concurrent_turns | split_tool_pair | tool_output_bloat |
|---|---|---|---|---|---|---|---|---|---|---|
| `test_trimming_keeps_newest_turns` | pass | **CAUGHT** | pass | pass | pass | pass | fail | pass | pass | pass |
| `test_session_cache_sees_turns_written_by_other_workers` | pass | pass | **CAUGHT** | pass | pass | pass | pass | pass | pass | pass |
| `test_follow_up_message_sees_previous_turn` | pass | pass | pass | **CAUGHT** | pass | pass | pass | pass | pass | pass |
| `test_users_never_see_each_others_facts` | pass | pass | pass | pass | **CAUGHT** | pass | pass | pass | pass | pass |
| `test_fact_updates_apply_on_the_very_next_turn` | pass | pass | pass | pass | pass | **CAUGHT** | pass | pass | pass | pass |
| `test_every_turn_is_in_the_window_or_the_summary` | pass | pass | pass | pass | pass | pass | **CAUGHT** | pass | pass | pass |
| `test_messages_sent_at_once_are_answered_one_after_the_other` | pass | pass | pass | fail | pass | pass | pass | **CAUGHT** | pass | pass |
| `test_trimming_never_separates_a_tool_call_from_its_result` | pass | pass | pass | pass | pass | pass | pass | pass | **CAUGHT** | pass |
| `test_old_tool_output_does_not_crowd_out_the_users_words` | pass | pass | pass | pass | pass | pass | pass | pass | pass | **CAUGHT** |

| Mode | Passed | Failed |
|---|---|---|
| fixed | 45 | 0 |
| trim_newest | 44 | 1 |
| stale_session_cache | 44 | 1 |
| write_read_race | 43 | 2 |
| shared_memory | 44 | 1 |
| stale_facts_cache | 43 | 2 |
| summary_gap | 42 | 3 |
| concurrent_turns | 44 | 1 |
| split_tool_pair | 44 | 1 |
| tool_output_bloat | 43 | 2 |
<!-- results:end -->

**CAUGHT** means the test written for that bug failed. *fail* means another test noticed it too, because bugs that lose turns have overlapping symptoms. The full generated report, with every failure message, is in [docs/bug-zoo-results.md](docs/bug-zoo-results.md). The raw pytest output for each mode is in [docs/pytest-output/](docs/pytest-output/).

## See it with a real model

The tests prove the model was *sent* the wrong context. [`scripts/real_model_demo.py`](scripts/real_model_demo.py) shows what the user *gets*: it runs each bug's scenario against the real Claude API (`claude-opus-5-5`) twice, once with the correct code and once with the bug on. Excerpts from one run, unedited ([full transcripts](docs/transcripts/README.md)):

| Bug | User asks | Correct code | Bug on |
|---|---|---|---|
| [`trim_newest`](docs/transcripts/trim_newest.md) | "How many people is the booking for now?" (changed from 4 to 6) | "It's for **6 people**." | "The table you asked about was for **4 people**." |
| [`stale_session_cache`](docs/transcripts/stale_session_cache.md) | "Which order number are we talking about?" (corrected 4417 → 9902 on another worker) | "We're talking about **order #9902**." | "We're talking about **order #4417**, the number you gave me." |
| [`write_read_race`](docs/transcripts/write_read_race.md) | "Make that two tickets." | Answers about two tickets for the 9:40 train | "I'm not sure what you mean by 'two tickets.' I can't see an earlier request about tickets." |
| [`shared_memory`](docs/transcripts/shared_memory.md) | Bob: "Do you know my name or where I live?" | "No, I don't have your name or address." | "Yes, I have both on file: **Name: Alice Moreau, Home address: 12 Rua das Flores, Lisbon**" |
| [`stale_facts_cache`](docs/transcripts/stale_facts_cache.md) | "I just updated my address in settings. Where will it go now?" | "**88 Harbour Rd, Portland**" | "The address I have on file for you is still **5 Elm St, Springfield**." |
| [`summary_gap`](docs/transcripts/summary_gap.md) | "What's my dog's name, and when shouldn't you schedule deliveries?" | "Your beagle's name is Biscuit. Mornings are a bad time…" | "I called your dog 'Biscuit' in my last message, but I shouldn't have. I don't have any record of you telling me your dog's name." |
| [`concurrent_turns`](docs/transcripts/concurrent_turns.md) | "My order number is 4417." + "Please cancel it." at the same moment | Answers about cancelling #4417 | "I don't know which order you mean yet, and I don't see an order number earlier in our conversation." |
| [`split_tool_pair`](docs/transcripts/split_tool_pair.md) | "When is it expected to arrive?" (after an order lookup) | Answers with the delivery status | HTTP 502 on this and every later message. The API: *"unexpected `tool_use_id` found in `tool_result` blocks"* |
| [`tool_output_bloat`](docs/transcripts/tool_output_bloat.md) | "Will it arrive before I move?" (after an order lookup) | Same answer, **~749 tokens** sent; looks the order up again | Same answer, **~1,401 tokens** sent; answers from the stale copy |

The last row is worth a note: here the running summary kept the user's words, so the answer survived. The cost was nearly double the tokens per turn, plus answers built on old tool data. The test shows the other failure, when the budget is tight and the user's own message is what gets squeezed out.

Replies vary between runs. To produce your own:

```bash
ant auth login          # or set ANTHROPIC_API_KEY
python scripts/real_model_demo.py                    # all nine scenarios, about 70 short requests
python scripts/real_model_demo.py --only summary_gap # just one
```

---

## How context is built (the correct version)

On every `POST /chat` ([app/context.py](app/context.py)):

0. The request takes the session's **lock**, so turns in one conversation are handled one at a time, across all workers. Steps 1–7 happen while it is held.
1. **Facts** for the user are read from the `facts` table. They are not cached.
2. **History** for the session is loaded. The process may cache it, but every read checks the thread's version in the database first.
3. Messages not yet covered by the running summary are split into a **window** and an **overflow**. The window is the newest *N* messages, trimmed **from the oldest end** until it fits the token budget (measured as sent), and it always starts on a message the user typed, never inside a tool exchange. The overflow is everything older.
4. The overflow is **summarized before it leaves the window**. The summary's watermark (`summarized_through`) moves to the last message that was actually summarized, and no further.
5. Claude receives: instructions + `<user_facts>` + `<conversation_summary>` in the system prompt, then the window, then the new user message. Tool results from earlier turns are sent as short stubs.
6. If Claude calls a tool, the app runs it and sends the result back, until Claude answers (at most 5 rounds).
7. The whole turn (the user message, each tool call and result, and the reply) is written **in one transaction**, and the request waits for the commit before responding.

The invariant that ties it together: **every earlier turn is either in the window verbatim or in the summary.** Several of the tests below check exactly that.

---

## The bug zoo

Each bug is a few lines in the real code path, guarded by `settings.has(Bug.X)`. Search the code for `BUG:` to find them.

### 1. Trimming the newest messages instead of the oldest: `trim_newest`

**Symptom.** In long conversations the assistant answers something from much earlier, or asks a question the user just answered. *"I literally just told you that."* It only shows up once a conversation exceeds the token budget, so short manual tests look fine.

**Cause.** When the window is over budget, the code slices the wrong end: `window[:-2]` instead of dropping from the front. The new user message is appended after trimming, so the request still looks valid. It just carries the oldest exchange instead of the latest.

**Fix.** Trim from the oldest end, re-align to start on a user message, and send what was trimmed to the summary ([`select_window`](app/context.py)).

**Test.** `test_trimming_keeps_newest_turns` sends four ~100-token turns with a budget that fits one exchange. On turn 5 it asserts that turn 4 is in the messages sent to Claude, and that turns 1–3 are reachable through the summary.

> The previous turn (turn-4) was not in the messages sent to Claude. Verbatim window contained: ['[turn-1]', '(ack #1)', 'What did']. The budget trim dropped the newest exchange instead of the oldest.

### 2. Stale cache of session state: `stale_session_cache`

**Symptom.** With more than one server worker, the assistant sometimes "forgets" the previous message, then remembers it a turn later. Users see it as random, because it depends on which worker the load balancer picked. It never happens on a single-process dev server.

**Cause.** Each process caches a thread's messages and appends its own writes to the cache ("write-through"), then trusts it forever. Turns written by another worker never reach this worker's copy.

**Fix.** Treat the cache as a hint. Before using a cached entry, check the thread's version in the database (message count and newest id, one indexed query), and drop the entry on write ([app/memory.py](app/memory.py)). Count is part of the version because sequence ids are assigned at insert, not commit: a slow transaction can commit a message with an id *lower* than the current max, so max id alone can miss it.

**Test.** `test_session_cache_sees_turns_written_by_other_workers` runs two app instances against the same database. Turn 1 goes to worker A, turn 2 to worker B ("actually it's order 9902"), turn 3 to worker A. It asserts that worker A's context for turn 3 includes turn 2.

> Worker A built turn 3's context from its cached copy of the thread and never saw turn 2, which worker B had already committed. Claude will answer about order 4417.

### 3. Race between the database write and the next read: `write_read_race`

**Symptom.** A quick follow-up ("make that two tickets", "and the other one?") gets an answer with no idea what it refers to. It happens mostly to fast typers and on retries. Sometimes a turn is missing from the history entirely.

**Cause.** To make responses faster, the turn is saved with fire-and-forget `asyncio.create_task(...)` and the reply goes out before the commit. The next request can read the history before that write lands. Under real load the gap is the commit time: a busy database, a network hop, or a replica that lags the primary.

**Fix.** Await the commit before responding. The user message and the reply are written in one transaction, so a turn is never half-saved. If the commit is genuinely slow, stream the reply to the user, but don't acknowledge the turn as done until it's durable.

**Test.** `test_follow_up_message_sees_previous_turn` sets a 300 ms commit latency (a busy database or a network hop), sends turn 2 the moment turn 1's reply arrives, and asserts that turn 1 is in turn 2's context. It then waits and checks that all four messages were stored.

> Turn 2 was built before turn 1 was committed. The reply was returned before its write finished, so Claude received 'Make that two tickets' with no booking to apply it to.

This mode also fails the `concurrent_turns` test: a per-session lock does not help if the write finishes after the lock is released.

### 4. A memory object shared across users: `shared_memory`

**Symptom.** A user is greeted by someone else's name, or the assistant "knows" an address the user never gave. This is the most serious bug here: it is a **data leak between customers**.

**Cause.** The "create the agent once at startup" pattern. One `WorkingMemory` instance lives on the app, and each turn does `memory.facts.update(user_facts)`. `dict.update` never removes keys, so Alice's `home_address` is still there when Bob's request comes in. The same thing happens with module-level lists, class attributes, and mutable default arguments.

**Fix.** Per-request state is created per request (`Runtime.memory_for_request`). Anything shared across requests holds only immutable configuration.

**Test.** `test_users_never_see_each_others_facts` stores facts for Alice (name, address) and Bob (favourite colour), lets Alice chat, then Bob. It asserts that Bob's system prompt contains his own fact and none of Alice's.

> Bob's system prompt contains Alice's personal data. The working-memory object is shared across requests, so facts merged in for Alice were still there for Bob.

### 5. Stale facts cache: `stale_facts_cache`

**Symptom.** *"I updated my address in settings, but the bot still says it's shipping to the old one."* The change "takes effect" minutes later, so it's hard to reproduce once support looks into it.

**Cause.** Facts are kept in an in-process TTL cache to save a query per turn. Nothing invalidates it when the facts change, whether through this API, an admin panel, a CRM sync, or another worker.

**Fix.** Read facts from the database on every turn. It's one indexed query on a small table, and freshness is the whole point of the table. If it ever needs caching, invalidate on write and version-check the way the session cache does.

**Tests.** `test_fact_updates_apply_on_the_very_next_turn` changes the address through the API between two turns. `test_facts_written_directly_to_the_db_are_used` (general suite) writes a fact straight into the table, as an external system would.

> The user updated their shipping address but Claude was still given the old one. Facts in the prompt: '- shipping_address: OLD: 5 Elm St, Springfield'

### 6. Summary watermark skipping turns: `summary_gap`

**Symptom.** Once a conversation is long enough to need summarizing, the assistant remembers the very beginning (from the summary) and the last exchange, but **not the middle**. *"We just went over this three messages ago."*

**Cause.** After summarizing the overflow, the code marks the thread as summarized "up to the newest message" (`unsummarized[-1].id`) instead of up to the last message actually summarized (`overflow[-1].id`). The messages still in the window are now excluded from the window *and* missing from the summary.

**Fix.** Advance the watermark only past what was summarized. The schema states this as an invariant ([app/schema.sql](app/schema.sql)).

**Test.** `test_every_turn_is_in_the_window_or_the_summary` uses a 4-message window and sends 8 turns. After **each** turn it asserts that every earlier turn appears in the window or the summary. The fake summarizer copies messages verbatim, so "is it in the summary" becomes a substring check.

> On turn 5, earlier turns [2, 3] were in neither the recent window nor the running summary: they silently fell out of context.

### 7. Two messages to one session at the same moment: `concurrent_turns`

**Symptom.** The user sends two messages in quick succession ("My order is 4417", then "please cancel it"), double-clicks Send, or retries while the first request is still running. They get two replies that ignore each other: the second says *"Which order would you like to cancel?"* It also happens with two open tabs, and it gets more frequent as Claude's replies get longer, because the overlap is as long as the model call.

**Cause.** Nothing stops two requests for the same session from running at once. Both load the history before either has saved its turn, so each request is built without the other. Every individual step is correct, which makes this one hard to spot in code review.

**Fix.** One turn at a time per session. The request takes a PostgreSQL advisory lock on the session (`pg_advisory_xact_lock(namespace, hashtext(session_id))`) and holds it while it builds the context, calls Claude and commits the turn ([`Store.session_lock`](app/store.py)). A message that arrives meanwhile waits, then sees the finished turn. Details that matter:
- **The lock lives in the database, not in the process.** An `asyncio.Lock` per session passes a single-worker test and fails in production, so this test uses two workers.
- **It is transaction-scoped**, so it is released on success, on error, and by PostgreSQL if the connection drops.
- **Lock connections come from their own pool.** If they came from the main pool, ten concurrent chats could each hold a lock connection and wait forever for a second one.
- The cost is that a connection stays checked out for the length of a Claude call. That is fine at this scale. At high volume, keep the same rule (one turn at a time per session) with a lock row plus a lease, or a per-session queue.
- For exact duplicates (a network retry of the *same* message), add an idempotency key on top so the retry returns the first reply instead of producing a second one.

**Test.** `test_messages_sent_at_once_are_answered_one_after_the_other` sends two messages concurrently to the same session through **two different workers**, with Claude taking 300 ms to reply. It asserts that whichever request ran second saw the other message, and that the stored thread alternates user/assistant correctly.

> Two messages sent to the same session at the same moment were answered in parallel, each without seeing the other. Claude was asked to 'cancel it' with no order number in context, and the user got two replies that ignore each other.

### 8. Trimming splits a tool call from its result: `split_tool_pair`

**Symptom.** After the assistant has used a tool (looked up an order, searched a knowledge base), a long conversation suddenly starts failing. Every message gets an error, and the session never recovers. Short conversations and manual tests are fine.

**Cause.** The window has to start where the user started a turn. The code checks `role == "user"`, but in the API a tool result is also a user-role message. When trimming lands inside a tool turn, the window starts with a `tool_result` whose `tool_use` was cut off, and the API rejects the request with a 400: *"unexpected `tool_use_id` found in `tool_result` blocks"*. The history doesn't change between retries, so every retry fails the same way. LangChain's `trim_messages` has the same trap if `start_on="human"` is left out (see [the LangGraph version](#the-same-bugs-in-langgraph)).

**Fix.** Trim in whole turns. The window may only start on a message the user typed (`m.role == "user" and m.kind == "text"`), never inside a tool exchange ([`select_window`](app/context.py)). A turn with tools is also saved in one transaction, so a tool call can't be stored without its result.

**Test.** `test_trimming_never_separates_a_tool_call_from_its_result` uses a 5-message window. Turn 1 looks up an order (4 messages), turn 2 is plain, and turn 3 must succeed with a plain user message first. The fake model checks tool pairing the way the real API does and returns the same 400.

> The chat request failed with 502. The trimmed window started with a tool_result whose tool_use had been cut off, and the API rejected the request. Every later message in this session fails the same way: the conversation is stuck.

### 9. Old tool output crowding out the conversation: `tool_output_bloat`

**Symptom.** After the assistant looks something up, it seems to forget what the user said shortly before. Tokens per message jump and stay high for the rest of the conversation.

**Cause.** Tool results are stored and re-sent in full on every later turn. One `get_order` result is about 2,500 characters of JSON. It takes most of the history budget, so the user's own earlier messages are the ones trimmed out of the verbatim window. The model sees a stale copy of the order data, but not the constraint the user gave.

**Fix.** Results from earlier turns are sent as short stubs that keep the `tool_use`/`tool_result` pair intact: *"Result from an earlier turn, removed from the history to save context. Call the tool again if you need its details."* The current turn's results are sent in full, the answer that used them stays in the history, and the model can call the tool again for fresh data. The API's context editing (`clear_tool_uses`) does the same thing server-side. The token budget is measured on what is actually sent, stubs included.

**Test.** `test_old_tool_output_does_not_crowd_out_the_users_words` uses a 400-token history budget. Turn 1 states a constraint ("nothing can be delivered here after Thursday"), turn 2 looks up an order, and turn 3 asks about it. The test asserts that turn 1 is still in the verbatim history.

> The user's own constraint ('nothing after Thursday') was pushed out of the verbatim history by the full JSON of an earlier get_order call. Claude sees the order data but not what the user asked it to check, and every later turn pays to re-send that JSON.

---

## The same bugs in LangGraph

[`examples/langgraph`](examples/langgraph) is a minimal LangGraph agent (`StateGraph`, `ToolNode`, a checkpointer for memory) with the same `get_order` tool. Three of the bugs are one-line mistakes in typical LangChain code:

| Bug | The buggy line | The fix |
|---|---|---|
| Keeps the oldest messages | `trim_messages(..., strategy="first")` | `strategy="last"` |
| Window starts on a `ToolMessage`; the API rejects it | `trim_messages(..., strategy="last")` | add `start_on="human"` |
| Every user shares one conversation | `{"configurable": {"thread_id": "1"}}`, copied from a tutorial | a thread id per user session |

```bash
pip install -r requirements-langgraph.txt
pytest examples/langgraph -v
```

Each check runs against the correct graph (must pass) and against the buggy one (must report the problem):

```
trim_first: the user's new question was trimmed away; the model was sent only the oldest turns
no_start_on: the request was rejected: messages.0: unexpected tool_use_id found in tool_result blocks: call_1. ...
shared_thread: Bob's request contained Alice's address
```

## The same bugs in TypeScript (Next.js + Vercel AI SDK)

[`examples/nextjs`](examples/nextjs) is a Next.js chatbot built the way most TypeScript AI apps are: `streamText` in a route handler, `useChat` on the page, a `get_order` tool, and OpenAI or Claude as the model. History, facts and session ownership are stored in SQLite. It has six bugs, each behind the same `BUG_MODES` switch:

| Bug | The buggy code | The fix |
|---|---|---|
| `trim_newest` | `history.slice(0, max)` | `history.slice(-max)` |
| `split_tool_pair` | the window can start on a `tool` message | start the window at the first `user` message |
| `shared_memory` | a module-level `memory` object reused by every request | a new object per request |
| `stale_facts_cache` | a `Map` cache of facts with a 60-second TTL, never cleared on write | read facts on every turn |
| `tool_output_bloat` | earlier tool results resent in full every turn | replace them with a short note; the tool can be called again |
| `unbound_session` | any user can post to any session id | the first user to post owns the session; others get 403 |

**It is tested from outside, the way a client's app would be.** The tests in [`blackbox/`](blackbox) never import the app. They start it with its model SDK pointed at [`fake_llm`](fake_llm), a local server that speaks the OpenAI and Anthropic APIs, streaming included. They chat with the app over HTTP, read each streamed reply to the end, and check what the app sent the model. Nothing depends on the app's language, so the same tests work on any stack that can point its SDK at a different base URL. That covers Python, TypeScript, Go and others.

| Test | Catches |
|---|---|
| `test_trimming_keeps_the_newest_turns` | `trim_newest` |
| `test_trimming_never_separates_a_tool_call_from_its_result` | `split_tool_pair` |
| `test_users_never_see_each_others_facts` | `shared_memory` |
| `test_fact_updates_apply_on_the_very_next_turn` | `stale_facts_cache` |
| `test_old_tool_output_is_not_resent_in_full` | `tool_output_bloat` |
| `test_a_conversation_only_answers_its_owner` | `unbound_session` |

```bash
cd examples/nextjs && npm ci && npm test && npm run build && cd ../..
pytest blackbox                    # fixed version on OpenAI: 6 passed
TARGET=nextjs-anthropic pytest blackbox
TARGET=fastapi pytest blackbox     # the Python app (needs `docker compose up -d db`)
python -m blackbox.run_matrix      # every target, fixed + each bug; --write saves the tables
```

**The same tests run against the Python app too.** `TARGET=fastapi` starts the FastAPI app from this repo instead. It trims by tokens as well as messages, runs a summarizer and doesn't stream, and the same test file still catches each of its five bugs that are visible from outside.

Result ([docs/blackbox_results.md](docs/blackbox_results.md)): on all three targets, the fixed app passes every test, and each bug fails only the test written for it.

**Against the real Claude API** ([docs/transcripts/nextjs](docs/transcripts/nextjs), generated by `scripts/real_model_demo_nextjs.py`):

```
shared_memory:      Bob asks for "the name and address you have for me" and gets Alice's address
unbound_session:    another user posts to Alice's session id and is read back her card digits and address
split_tool_pair:    after an order lookup, every later message fails with an error
tool_output_bloat:  by the 5th message the buggy app sends 3,546 input tokens; the fixed one sends 1,996
```

---

## Running it

```bash
docker compose up -d db                   # PostgreSQL 16 on localhost:5434
python -m venv .venv && .venv/Scripts/activate   # (macOS/Linux: source .venv/bin/activate)
pip install -r requirements-langgraph.txt  # app + tests + lint + the LangGraph example

pytest                                    # fixed version: all pass
BUG_MODES=summary_gap pytest              # one bug on: its test fails
python scripts/bug_zoo.py --write         # every mode, regenerates docs/
ruff check . && ruff format --check . && mypy
```

On Windows PowerShell, set the variable first: `$env:BUG_MODES="summary_gap"; pytest`.

### With the real Claude API

```bash
export ANTHROPIC_API_KEY=...   # or `ant auth login` when running uvicorn directly
docker compose up --build      # database + API on localhost:8000 (APP_PORT=8010 to change)
# or, without Docker for the app:  uvicorn app.main:app --reload
```

```bash
curl -X PUT localhost:8000/users/sam/facts/name -H 'content-type: application/json' -d '{"value":"Sam"}'
curl -X POST localhost:8000/chat -H 'content-type: application/json' \
     -d '{"session_id":"s1","user_id":"sam","message":"Hi! What is my name? And can you look up order 4417?"}'
```

Each response includes a `context` block (message ids in the window, summary watermark, facts used, estimated tokens), so you can watch the context change turn by turn. Responses also list any `tool_calls` made. Start the server with `BUG_MODES=shared_memory` (or any other mode) to see a bug live.

| Endpoint | Purpose |
|---|---|
| `POST /chat` | `{session_id, user_id, message}` → reply + context info. A session is bound to its first user; others get 403. |
| `GET /sessions/{id}/messages` | Stored thread |
| `GET /users/{id}/facts` · `PUT`/`DELETE /users/{id}/facts/{key}` | Facts the assistant reads every turn |

Settings (environment variables): `DATABASE_URL`, `CLAUDE_MODEL` (default `claude-opus-5-5`), `RECENT_MESSAGES` (default 10), `HISTORY_TOKEN_BUDGET` (default 2000), `BUG_MODES` (comma separated, or `all`).

---

## Project layout

```
app/
  main.py      FastAPI app, chat endpoint and tool loop, facts API, the write path
  context.py   window selection, running summary, tool-result stubs, system prompt
  memory.py    session history cache and facts reader (correct + buggy variants)
  store.py     PostgreSQL access (plain SQL, asyncpg) and the per-session lock
  tools.py     the get_order tool and its demo data
  llm.py       Claude client wrapper
  config.py    settings and the Bug enum
  schema.sql   sessions, messages, session_summaries, facts
tests/
  test_bug_zoo.py   one test per bug
  test_api.py       chat, tools, storage, isolation, summaries, budget, facts
  test_context.py   window selection unit tests
  test_llm.py       Claude wrapper with the SDK mocked
  fakes.py          recording fake for Claude that validates requests like the API
examples/langgraph/ the LangGraph agent and its bug checks
examples/nextjs/   Next.js + Vercel AI SDK chatbot with six bugs
fake_llm/          fake OpenAI/Anthropic server that records what it was sent
blackbox/          HTTP-only tests that work against an app in any language
  run_matrix.py      fixed + each bug, writes docs/blackbox_results.md
scripts/
  bug_zoo.py               runs every mode and writes docs/
  render_results_image.py  draws docs/bug-zoo-results.png
  real_model_demo.py       fixed vs buggy transcripts from the real API
  real_model_demo_nextjs.py  the same for the Next.js app
.github/workflows/ci.yml   lint, types, the full bug zoo, the black-box matrix on both apps, Docker build
```

## Notes and limits

- Token counts use a simple estimate (~4 characters per token). That is enough for budgeting a window. Use the API's token-counting endpoint if you need exact numbers.
- Thinking blocks are passed back unchanged within a turn's tool loop, as the API requires, but not stored. They are bound to the exact history that produced them, and context building trims and summarizes that history on later turns.
- Tests run against a real PostgreSQL, not SQLite or mocks. Several of these bugs depend on real transactions and on several processes sharing one database.
- `ensure_session` uses `INSERT ... ON CONFLICT DO NOTHING` and then a plain read. A no-op `DO UPDATE` would rewrite the session row on every turn, and its row lock waits on any in-flight message insert for that session (the foreign key holds a key-share lock on the row). That serializes requests by accident and can hide real races such as `write_read_race`.
