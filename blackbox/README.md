# Black-box context tests

These tests check a chatbot from the outside. They start the app with its model SDK pointed at [fake_llm](../fake_llm), send it messages over HTTP the way a user would, and then check what the app sent the model. They never import the app's code, so they work the same on a Python, TypeScript or Go app.

**Shown on two apps.** The same test file runs, without per-app code, against:

- the Next.js + Vercel AI SDK app in [examples/nextjs](../examples/nextjs), on OpenAI and on Claude (`nextjs`, `nextjs-anthropic`)
- the FastAPI + PostgreSQL + `anthropic` SDK app in [app/](../app) (`fastapi`)

The two apps trim history differently (by message count, and by message count plus a token budget), stream differently, and store tool calls differently. The tests still catch every bug that exists in each app ([docs/blackbox_results.md](../docs/blackbox_results.md)).

| Test | What a user of the buggy app sees |
|---|---|
| `test_trimming_keeps_the_newest_turns` | In long chats, it answers an older message instead of the one just asked. |
| `test_trimming_never_separates_a_tool_call_from_its_result` | After a lookup, every message errors and the chat never recovers. |
| `test_users_never_see_each_others_facts` | The assistant uses someone else's name or address. |
| `test_fact_updates_apply_on_the_very_next_turn` | An updated address is ignored for a while. |
| `test_old_tool_output_is_not_resent_in_full` | Nothing visible; input tokens and cost grow with every lookup. |
| `test_a_conversation_only_answers_its_owner` | Anyone with a session id can read that conversation through the model. |

**Streaming.** A streamed reply starts with HTTP 200 before the model has answered. If the model call then fails, the failure arrives inside the stream. So the target reads every reply to the end (`read_ui_message_stream` for the Vercel AI SDK format) and counts an error chunk as a failed turn. Checking the status code alone would pass a chat that is broken for good.

## Run

```bash
cd examples/nextjs && npm ci && npm run build && cd ../..
pytest blackbox                                  # fixed app on OpenAI: 6 passed
TARGET=nextjs-anthropic pytest blackbox          # the same app on Claude
docker compose up -d db && TARGET=fastapi pytest blackbox   # the Python app
BUG_MODES=shared_memory pytest blackbox          # that bug's test fails
python -m blackbox.run_matrix --write docs/blackbox_results.md   # every target, fixed + each bug it has
```

The matrix tries each bug named by a test's `@pytest.mark.catches(...)`, so a new test and its bug are picked up without editing the runner.

## Pointing it at another app

Write a target in [targets.py](targets.py) with three methods:

- `chat(session_id, user_id, message)`: send one message and return a `ChatResult` (status, reply, error).
- `set_fact(user_id, key, value)`: store something the app should know about the user.
- `stop()`: shut the app down.

Its constructor starts the app with its model base URL set to the fake (`OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL` or the app's own setting). Register it in `TARGETS` and list its bug modes in `TARGET_BUGS` (none, for a client's app), then run `TARGET=<name> pytest blackbox`. The tests themselves don't change.

Two things make the tests portable. They look only at requests that offer the chat tools, so an app's other model calls (summaries, titles, moderation) don't confuse them. And they never hard-code a tool's output: the tool-output test finds the full result in the lookup's own turn, then checks it isn't resent later.

Most context bugs can be caught this way. A few can't: races that depend on exact timing, bugs that only appear with several server processes, and mistakes inside a summarizer. Those need tests written against the app's own code or deployment, like the ones in [tests/](../tests).
