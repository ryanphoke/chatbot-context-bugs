/**
 * Conversation and user-fact storage in SQLite (built into Node 24 as node:sqlite).
 * Every message is stored in the AI SDK's ModelMessage shape, so a stored
 * conversation can be sent back to the model as it is.
 */

import { mkdirSync } from "node:fs";
import { dirname } from "node:path";
import { DatabaseSync } from "node:sqlite";
import type { ModelMessage } from "ai";

let db: DatabaseSync | undefined;

function open(): DatabaseSync {
  if (!db) {
    const path = process.env.DB_PATH ?? "data/chat.db";
    mkdirSync(dirname(path), { recursive: true });
    db = new DatabaseSync(path);
    db.exec(`
      PRAGMA journal_mode = WAL;
      CREATE TABLE IF NOT EXISTS messages (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT NOT NULL,
        user_id    TEXT NOT NULL,
        message    TEXT NOT NULL
      );
      CREATE INDEX IF NOT EXISTS messages_session ON messages (session_id, id);
      CREATE TABLE IF NOT EXISTS sessions (
        session_id TEXT PRIMARY KEY,
        user_id    TEXT NOT NULL
      );
      CREATE TABLE IF NOT EXISTS facts (
        user_id TEXT NOT NULL,
        key     TEXT NOT NULL,
        value   TEXT NOT NULL,
        PRIMARY KEY (user_id, key)
      );
    `);
  }
  return db;
}

export function loadMessages(sessionId: string): ModelMessage[] {
  const rows = open()
    .prepare("SELECT message FROM messages WHERE session_id = ? ORDER BY id")
    .all(sessionId) as { message: string }[];
  return rows.map((r) => JSON.parse(r.message) as ModelMessage);
}

export function appendMessages(sessionId: string, userId: string, messages: ModelMessage[]): void {
  const insert = open().prepare("INSERT INTO messages (session_id, user_id, message) VALUES (?, ?, ?)");
  for (const m of messages) insert.run(sessionId, userId, JSON.stringify(m));
}

/** The user a session belongs to. The first user to post in a session becomes its owner. */
export function claimSession(sessionId: string, userId: string): string {
  const conn = open();
  conn.prepare("INSERT OR IGNORE INTO sessions (session_id, user_id) VALUES (?, ?)").run(sessionId, userId);
  const row = conn.prepare("SELECT user_id FROM sessions WHERE session_id = ?").get(sessionId) as { user_id: string };
  return row.user_id;
}

export function getFacts(userId: string): Record<string, string> {
  const rows = open().prepare("SELECT key, value FROM facts WHERE user_id = ? ORDER BY key").all(userId) as {
    key: string;
    value: string;
  }[];
  return Object.fromEntries(rows.map((r) => [r.key, r.value]));
}

export function setFact(userId: string, key: string, value: string): void {
  open()
    .prepare(
      "INSERT INTO facts (user_id, key, value) VALUES (?, ?, ?) ON CONFLICT (user_id, key) DO UPDATE SET value = excluded.value",
    )
    .run(userId, key, value);
}
