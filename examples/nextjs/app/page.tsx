"use client";

import { useChat } from "@ai-sdk/react";
import { DefaultChatTransport, isTextUIPart, type UIMessage } from "ai";
import { type FormEvent, useState } from "react";

const USER_ID = "demo-user";

// The server keeps the conversation, so only the newest message is sent.
// (The default sends the whole client-side history on every turn.)
const transport = new DefaultChatTransport({
  api: "/api/chat",
  prepareSendMessagesRequest: ({ id, messages }) => ({
    body: { session_id: id, user_id: USER_ID, message: textOf(messages[messages.length - 1]) },
  }),
});

function textOf(message: UIMessage | undefined): string {
  return (message?.parts ?? [])
    .filter(isTextUIPart)
    .map((p) => p.text)
    .join("");
}

export default function Chat() {
  const { messages, sendMessage, status, error } = useChat({ transport });
  const [input, setInput] = useState("");
  const busy = status === "submitted" || status === "streaming";

  function send(event: FormEvent) {
    event.preventDefault();
    const text = input.trim();
    if (!text || busy) return;
    setInput("");
    void sendMessage({ text });
  }

  return (
    <main>
      <h1>Store support</h1>
      {messages.map((m) => (
        <p key={m.id}>
          <strong>{m.role === "user" ? "You" : "Assistant"}:</strong> {textOf(m)}
        </p>
      ))}
      {error && <p style={{ color: "crimson" }}>{error.message}</p>}
      <form onSubmit={send} style={{ display: "flex", gap: 8 }}>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask about an order…"
          style={{ flex: 1, padding: 8 }}
        />
        <button type="submit" disabled={busy}>
          Send
        </button>
      </form>
    </main>
  );
}
