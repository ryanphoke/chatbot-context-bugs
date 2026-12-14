# Next.js + Vercel AI SDK chatbot, with four context bugs

A small chatbot in the shape of many TypeScript AI apps: a Next.js route handler calls `generateText` from the Vercel AI SDK, with one tool (`get_order`). Chat history and per-user facts are stored in SQLite (`node:sqlite`). Four common context bugs are built in, each behind `BUG_MODES`:

| Mode | Where | The bug |
|---|---|---|
| `trim_newest` | [lib/context.ts](lib/context.ts) | `slice(0, max)` keeps the oldest messages, so the newest question is dropped |
| `split_tool_pair` | [lib/context.ts](lib/context.ts) | the window can start on a tool result whose call was trimmed; the API rejects every later turn |
| `shared_memory` | [lib/facts.ts](lib/facts.ts) | one module-level object holds facts for every request, so users see each other's data |
| `stale_facts_cache` | [lib/facts.ts](lib/facts.ts) | facts are cached for 60 s and the cache isn't cleared on write |

The tests that catch them are in [blackbox/](../../blackbox): they drive this app over HTTP and check what it sent the model. There are unit tests for the window logic too (`npm test`).

## Run

```bash
npm ci
npm test && npm run typecheck
npm run build

# with a real model
OPENAI_API_KEY=sk-... npm start          # http://localhost:3000

# with the fake model server (from the repo root: python -m fake_llm --port 8787)
OPENAI_BASE_URL=http://127.0.0.1:8787/v1 OPENAI_API_KEY=test BUG_MODES=shared_memory npm start
```

| Setting | Default |
|---|---|
| `CHAT_MODEL` | `gpt-5-mini` |
| `MAX_HISTORY_MESSAGES` | `20` |
| `DB_PATH` | `data/chat.db` |
| `BUG_MODES` | none (comma-separated list) |

| Endpoint | Body |
|---|---|
| `POST /api/chat` | `{session_id, user_id, message}` → `{reply}` |
| `PUT /api/users/{userId}/facts/{key}` | `{value}` |

The example uses the OpenAI provider because it is the most common one in Vercel AI SDK apps. Swapping in `@ai-sdk/anthropic` changes one import, and the fake server speaks both APIs.
