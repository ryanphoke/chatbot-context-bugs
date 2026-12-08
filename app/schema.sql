-- One row per conversation thread. A session belongs to exactly one user.
CREATE TABLE IF NOT EXISTS sessions (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Every message in every thread. `id` is a global, monotonically increasing
-- sequence, so "newest" and "oldest" are never ambiguous (timestamps can tie).
-- A turn that uses tools is stored as: user text, then one or more
-- (assistant tool_use, user tool_result) pairs, then the assistant's answer.
CREATE TABLE IF NOT EXISTS messages (
    id          BIGSERIAL PRIMARY KEY,
    session_id  TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role        TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content     TEXT NOT NULL,
    -- API content blocks for tool turns (tool_use / tool_result), NULL for
    -- plain text messages. `content` always holds a readable text rendering,
    -- which is what the summarizer reads.
    blocks      JSONB,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE messages ADD COLUMN IF NOT EXISTS blocks JSONB;
CREATE INDEX IF NOT EXISTS messages_session_id_idx ON messages (session_id, id);

-- Running summary of the part of a thread that no longer fits in the window.
-- `summarized_through` is the id of the last message folded into `summary`.
-- Invariant: every message with id <= summarized_through is in the summary,
-- every message with id > summarized_through is NOT.
CREATE TABLE IF NOT EXISTS session_summaries (
    session_id          TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    summary             TEXT NOT NULL DEFAULT '',
    summarized_through  BIGINT NOT NULL DEFAULT 0,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Durable facts about a user that the assistant reads on EVERY turn.
-- Anything (this API, an admin tool, a CRM sync) may update them at any time.
CREATE TABLE IF NOT EXISTS facts (
    user_id     TEXT NOT NULL,
    key         TEXT NOT NULL,
    value       TEXT NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, key)
);
