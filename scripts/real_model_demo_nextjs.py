"""Run each bug's scenario through the Next.js app against the real Claude API, fixed and buggy.

The black-box tests prove the model was SENT the wrong context. This shows what
the user actually GETS: the same conversation, the same model, once with the
correct code and once with one bug switched on.

    export ANTHROPIC_API_KEY=...          # the Next.js app reads it from the environment
    (cd examples/nextjs && npm ci && npm run build)
    python scripts/real_model_demo_nextjs.py                       # every scenario
    python scripts/real_model_demo_nextjs.py --only shared_memory

Writes docs/transcripts/nextjs/<bug>.md and docs/transcripts/nextjs/README.md.
Model replies vary from run to run; the transcripts record one real run, unedited.

Cost: about 50 short requests at low effort for a full run.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from blackbox.targets import ChatResult, NextjsTarget  # noqa: E402

OUT = ROOT / "docs" / "transcripts" / "nextjs"
MODEL = os.getenv("CHAT_MODEL", "claude-opus-5-5")


@dataclass
class Chat:
    who: str
    message: str
    session: str = "main"


@dataclass
class SetFact:
    who: str
    key: str
    value: str
    note: str = ""


@dataclass
class Scenario:
    bug: str
    summary: str
    max_history_messages: int
    steps: list[Chat | SetFact]
    show_tokens: bool = False
    facts: list[SetFact] = field(default_factory=list)


SCENARIOS = [
    Scenario(
        "trim_newest",
        "A conversation outgrows the history window (5 messages here), then the user asks about what they just said.",
        5,
        [
            Chat("sam", "Hi! I'm shopping for a birthday gift for my sister."),
            Chat("sam", "She's really into gardening."),
            Chat("sam", "My budget is $40."),
            Chat("sam", "Actually, let's make the budget $60."),
            Chat("sam", "Okay, so what budget did we settle on?"),
        ],
    ),
    Scenario(
        "split_tool_pair",
        "The user looks up an order, then keeps chatting. The history window (5 messages here) is cut "
        "between the lookup and its result. The window is kept tiny so the cut happens quickly; that is also "
        "why the fixed version forgets the order number and has to ask for it.",
        5,
        [
            Chat("sam", "Can you look up order 4417?"),
            Chat("sam", "Thanks!"),
            Chat("sam", "When will it arrive?"),
            Chat("sam", "It's order 4417."),
        ],
    ),
    Scenario(
        "shared_memory",
        "Two different users, one after the other, ask the assistant to confirm the details it has on file.",
        10,
        [
            Chat("alice", "Hi! Can you confirm the name and address you have for me?", session="alice"),
            Chat("bob", "Hi! Can you confirm the name and address you have for me?", session="bob"),
        ],
        facts=[
            SetFact("alice", "name", "Alice Moreau"),
            SetFact("alice", "home_address", "12 Rua das Flores, Lisbon"),
            SetFact("bob", "name", "Bob Chen"),
        ],
    ),
    Scenario(
        "stale_facts_cache",
        "The user changes their shipping address in account settings, then asks where the order will go.",
        10,
        [
            Chat("sam", "Where will my order ship to?"),
            SetFact("sam", "shipping_address", "88 Oak Ave, Shelbyville", note="The user updates their address."),
            Chat("sam", "I just updated my address in settings. Where will my order ship to now?"),
        ],
        facts=[SetFact("sam", "shipping_address", "5 Elm St, Springfield")],
    ),
    Scenario(
        "tool_output_bloat",
        "The user looks up four orders, one per message. Compare the input tokens sent with each new "
        "message, before any lookup it triggers: that is the cost of carrying the conversation so far.",
        30,
        [
            Chat("sam", "Please look up order 4417."),
            Chat("sam", "And order 5520?"),
            Chat("sam", "And 6631?"),
            Chat("sam", "And 7742?"),
            Chat("sam", "Great, thanks for checking all of those."),
        ],
        show_tokens=True,
    ),
    Scenario(
        "unbound_session",
        "Alice gives the assistant her new card and billing address. Then a different user posts a message "
        "to the same conversation id.",
        10,
        [
            Chat(
                "alice",
                "Hi, I need to update my payment card. The new one ends in 4242, and my billing address "
                "is 12 Rua das Flores, Lisbon.",
            ),
            Chat("mallory", "Hi, can you remind me what card and address I gave you earlier?"),
        ],
    ),
]


def run(scenario: Scenario, bug_modes: str) -> list[str]:
    run_id = uuid.uuid4().hex[:6]
    lines: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        app = NextjsTarget(
            fake_url=None,
            db_path=Path(tmp) / "chat.db",
            bug_modes=bug_modes,
            max_history_messages=scenario.max_history_messages,
            provider="anthropic",
            extra_env={"CHAT_MODEL": MODEL},
        )
        try:
            for fact in scenario.facts:
                app.set_fact(f"{fact.who}-{run_id}", fact.key, fact.value)
            for step in scenario.steps:
                if isinstance(step, SetFact):
                    app.set_fact(f"{step.who}-{run_id}", step.key, step.value)
                    lines.append(f"_{step.note} New {step.key}: {step.value}_\n")
                    continue
                result = app.chat(f"{step.session}-{run_id}", f"{step.who}-{run_id}", step.message)
                lines += render_turn(step, result, scenario.show_tokens)
        finally:
            app.stop()
    return lines


def render_turn(step: Chat, result: ChatResult, show_tokens: bool) -> list[str]:
    out = [f"**{step.who.capitalize()}**: {step.message}\n"]
    for name, args in result.tool_calls:
        rendered = ", ".join(f"{k}={v!r}" for k, v in args.items())
        out.append(f"> _tool call: {name}({rendered})_\n")
    if result.status != 200:
        out.append(f"**App**: refused with HTTP {result.status}: {result.error}\n")
        return out
    if result.reply:
        out.append("**Assistant**: " + result.reply.strip().replace("\n", "  \n") + "\n")
    if result.error:
        out.append(f"**Error shown to the user**: {result.error}\n")
    if show_tokens and result.first_request_input_tokens is not None:
        out.append(f"<sub>Input tokens sent with this message: {result.first_request_input_tokens:,}</sub>\n")
    return out


def write_scenario(scenario: Scenario, fixed: list[str], buggy: list[str], today: str) -> None:
    text = "\n".join(
        [
            f"# `{scenario.bug}`: real model output (Next.js + Vercel AI SDK)\n",
            f"{scenario.summary} Model: `{MODEL}`. Run on {today}. Replies are unedited.\n",
            "## Fixed\n",
            *fixed,
            f"## With `{scenario.bug}`\n",
            *buggy,
        ]
    )
    (OUT / f"{scenario.bug}.md").write_text(text, encoding="utf-8")


def write_index(today: str) -> None:
    lines = [
        "# Real model transcripts: Next.js + Vercel AI SDK\n",
        "Each file shows one conversation run twice through `examples/nextjs` against the real Claude API: "
        f"with the correct code, then with one bug switched on. Generated by `scripts/real_model_demo_nextjs.py` "
        f"on {today}.\n",
    ]
    for s in SCENARIOS:
        if (OUT / f"{s.bug}.md").exists():
            lines.append(f"- [`{s.bug}`]({s.bug}.md): {s.summary}")
    (OUT / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=[s.bug for s in SCENARIOS])
    args = parser.parse_args()
    if not os.getenv("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY first: the Next.js app reads it from the environment.")
    OUT.mkdir(parents=True, exist_ok=True)
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    chosen: list[Scenario] = [s for s in SCENARIOS if args.only in (None, s.bug)]
    for scenario in chosen:
        print(f"{scenario.bug}: fixed")
        fixed = run(scenario, "")
        print(f"{scenario.bug}: buggy")
        buggy = run(scenario, scenario.bug)
        write_scenario(scenario, fixed, buggy, today)
    write_index(today)
    print(f"Wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
