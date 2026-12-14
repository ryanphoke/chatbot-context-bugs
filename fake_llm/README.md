# fake_llm: a stand-in model server for tests

A small local server that answers like the OpenAI and Anthropic APIs, records every request it gets, and rejects malformed ones with the same kind of 400 the real APIs return. Point an app's model SDK at it, and a test can check exactly what the app sent the model without spending money or getting a different answer each run.

| Endpoint | What it does |
|---|---|
| `POST /v1/chat/completions` | OpenAI Chat Completions, streaming and non-streaming |
| `POST /v1/messages` | Anthropic Messages, streaming and non-streaming |
| `GET /_fake/calls` | every request received, plus any rejected ones |
| `POST /_fake/reset` | forget what was recorded |

Streamed replies arrive a word at a time, as they do from the real APIs. Replies are scripted. A user message containing "look up order 4417" makes the model call the `get_order` tool. Anything else gets `(ack #n)`. A request whose tool calls and tool results don't pair up is rejected, which is how the "trimming split a tool call from its result" bug shows up in production.

## Use it

From Python tests:

```python
from fake_llm import FakeLLMServer

with FakeLLMServer() as fake:
    # start the app with OPENAI_BASE_URL=fake.openai_base_url (or ANTHROPIC_BASE_URL=fake.url)
    ...
    assert "Alice" not in fake.last.system
```

Standalone, for an app in any language:

```bash
python -m fake_llm --port 8787
OPENAI_BASE_URL=http://127.0.0.1:8787/v1 OPENAI_API_KEY=test npm start
curl localhost:8787/_fake/calls
```

Its own tests are in [tests/test_fake_llm_server.py](../tests/test_fake_llm_server.py).
