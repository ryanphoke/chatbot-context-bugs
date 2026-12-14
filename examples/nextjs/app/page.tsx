"use client";

import { type FormEvent, useState } from "react";

type Line = { who: "you" | "assistant"; text: string };

export default function Chat() {
  const [sessionId] = useState(() => crypto.randomUUID());
  const [lines, setLines] = useState<Line[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);

  async function send(event: FormEvent) {
    event.preventDefault();
    const message = input.trim();
    if (!message || busy) return;
    setInput("");
    setBusy(true);
    setLines((l) => [...l, { who: "you", text: message }]);
    const resp = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, user_id: "demo-user", message }),
    });
    const data = await resp.json();
    setLines((l) => [...l, { who: "assistant", text: data.reply ?? data.error }]);
    setBusy(false);
  }

  return (
    <main>
      <h1>Store support</h1>
      {lines.map((line, i) => (
        <p key={i}>
          <strong>{line.who === "you" ? "You" : "Assistant"}:</strong> {line.text}
        </p>
      ))}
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
