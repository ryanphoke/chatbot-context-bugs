# Black-box context tests

These tests check a chatbot from the outside. They start the app with its model SDK pointed at [fake_llm](../fake_llm), send it messages over HTTP the way a user would, and then check what the app sent the model. They never import the app's code, so they work the same on a Python, TypeScript or Go app.

| Test | What a user of the buggy app sees |
|---|---|
| `test_trimming_keeps_the_newest_turns` | In long chats, it answers an older question instead of the one just asked. |
| `test_trimming_never_separates_a_tool_call_from_its_result` | After a lookup, every message errors and the chat never recovers. |
| `test_users_never_see_each_others_facts` | The assistant uses someone else's name or address. |
| `test_fact_updates_apply_on_the_very_next_turn` | An updated address is ignored for a while. |

## Run

```bash
cd examples/nextjs && npm ci && npm run build && cd ../..
pytest blackbox                                  # fixed app: 4 passed
BUG_MODES=shared_memory pytest blackbox          # that bug's test fails
python -m blackbox.run_matrix --write docs/blackbox_results.md
```

## Pointing it at another app

Write a `Target` in [targets.py](targets.py) with three methods:

- `chat(session_id, user_id, message)`: send one message; return the HTTP response.
- `set_fact(user_id, key, value)`: store something the app should know about the user.
- `stop()`: shut the app down.

Its constructor starts the app with its model base URL set to the fake (`OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL` or the app's own setting). Register the class in `TARGETS`, then run with `TARGET=<name> pytest blackbox`. The tests themselves don't change.

Five of the nine bugs in the main project can be caught this way. Four are in this suite. The fifth, `tool_output_bloat`, is visible from outside too. The others depend on timing (`write_read_race`, `concurrent_turns`), on several server processes (`stale_session_cache`) or on the summarizer's internals (`summary_gap`), and need tests written against the app's own code or deployment.
