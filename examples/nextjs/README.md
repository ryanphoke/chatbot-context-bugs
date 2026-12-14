# Next.js + Vercel AI SDK chatbot, with six context bugs

A small chatbot in the shape of most TypeScript AI apps: a Next.js route handler streams replies with `streamText` from the Vercel AI SDK, and the page reads them with `useChat`. It has one tool (`get_order`) and runs on OpenAI or Claude. Chat history, per-user facts and session ownership are stored in SQLite (`node:sqlite`). Six common context bugs are built in, each behind `BUG_MODES`:

| Mode | Where | The bug | What users see |
|---|---|---|---|
| `trim_newest` | [lib/context.ts](lib/context.ts) | `slice(0, max)` keeps the oldest messages | It answers something they said earlier, not what they just asked |
| `split_tool_pair` | [lib/context.ts](lib/context.ts) | the window can start on a tool result whose call was trimmed | After a lookup, every message errors and the chat never recovers |
| `shared_memory` | [lib/facts.ts](lib/facts.ts) | one module-level object holds facts for every request | Another user's address in their answer |
| `stale_facts_cache` | [lib/facts.ts](lib/facts.ts) | facts cached for 60 s, not cleared on write | An updated address is ignored |
| `tool_output_bloat` | [lib/context.ts](lib/context.ts) | old tool results resent in full on every turn | Nothing, until the bill: input tokens grow with every lookup |
| `unbound_session` | [app/api/chat/route.ts](app/api/chat/route.ts) | no check that a session belongs to the user posting to it | Anyone with a session id can read that conversation through the model |

The tests that catch them are in [blackbox/](../../blackbox). They drive this app over HTTP, read the streamed reply the way `useChat` does, and check what the app sent the model. Unit tests for the window logic: `npm test`.

**With a real model:** [docs/transcripts/nextjs](../../docs/transcripts/nextjs) has each scenario run against Claude, fixed and buggy, unedited. In one, a second user asks for "the name and address you have for me" and gets Alice's address. In another, the buggy app sends 78% more input tokens by the fifth message.

## How a turn works

1. The client sends only the new message (`prepareSendMessagesRequest` in [app/page.tsx](app/page.tsx)). The server owns the conversation.
2. The route checks the session belongs to this user, loads the stored history, keeps the newest `MAX_HISTORY_MESSAGES` starting at a user message, and shortens tool results from earlier turns.
3. Facts are read fresh for this user into a per-request object, and go in the instructions.
4. `streamText` runs the model and tool loop, and the reply streams back as a UI message stream. Token usage goes in the message metadata.
5. The turn is saved **before** the stream closes, so a quick follow-up can't arrive before it's stored. A failed turn is not saved.

## Run

```bash
npm ci
npm test && npm run typecheck
npm run build

# with a real model
OPENAI_API_KEY=sk-... npm start                                  # http://localhost:3000
CHAT_PROVIDER=anthropic ANTHROPIC_API_KEY=sk-ant-... npm start

# with the fake model server (from the repo root: python -m fake_llm --port 8787)
OPENAI_BASE_URL=http://127.0.0.1:8787/v1 OPENAI_API_KEY=test BUG_MODES=shared_memory npm start
```

| Setting | Default |
|---|---|
| `CHAT_PROVIDER` | `openai` (or `anthropic`) |
| `CHAT_MODEL` | `gpt-5-mini` / `claude-opus-5-5` |
| `MAX_HISTORY_MESSAGES` | `20` |
| `DB_PATH` | `data/chat.db` |
| `BUG_MODES` | none (comma-separated list) |

On Claude, the app sets low effort (a short support chat needs little thinking) and server-side fallbacks, so a reply a safety classifier declines is retried on a fallback model instead of failing.

| Endpoint | Body |
|---|---|
| `POST /api/chat` | `{session_id, user_id, message}` → AI SDK UI message stream (403 if the session belongs to someone else) |
| `PUT /api/users/{userId}/facts/{key}` | `{value}` |

`user_id` comes from the request body to keep the example small. In a real app it comes from the signed-in session, never from the client.
