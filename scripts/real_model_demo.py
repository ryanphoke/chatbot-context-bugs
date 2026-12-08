"""Run each bug's scenario against the real Claude API, fixed and buggy, and save the transcripts.

The test suite proves the model was SENT the wrong context. This shows what the
user actually GETS: the same conversation, the same model, once with the
correct code and once with one bug switched on.

    ant auth login          # or set ANTHROPIC_API_KEY
    docker compose up -d db
    python scripts/real_model_demo.py                  # every scenario
    python scripts/real_model_demo.py --only summary_gap

Writes docs/transcripts/<bug>.md and docs/transcripts/README.md. Model replies
vary from run to run; the transcripts record one real run, unedited.

Cost: about 70 short requests at low effort for a full run.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import Bug, Settings  # noqa: E402
from app.main import create_app  # noqa: E402

OUT = ROOT / "docs" / "transcripts"


@dataclass
class Line:
    who: str  # "user", "assistant", "note", "context"
    text: str
    worker: str = ""


@dataclass
class Run:
    lines: list[Line] = field(default_factory=list)


class Demo:
    """One or more app instances (workers) sharing the database, driven over HTTP in-process."""

    def __init__(self, settings: Settings, run: Run, prefix: str):
        self.settings = settings
        self.run = run
        self.prefix = prefix
        self.workers: dict[str, tuple[httpx.AsyncClient, object]] = {}

    async def worker(self, name: str, **overrides) -> httpx.AsyncClient:
        if name not in self.workers:
            app = create_app(replace(self.settings, **overrides))
            await app.state.runtime.start()
            client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://demo", timeout=300)
            self.workers[name] = (client, app.state.runtime)
        return self.workers[name][0]

    def sid(self, session: str) -> str:
        return f"{self.prefix}-{session}"

    def uid(self, user: str) -> str:
        return f"{self.prefix}-{user}"

    async def say(self, text: str, *, user: str = "sam", session: str = "s1", worker: str = "A") -> None:
        client = await self.worker(worker)
        label = worker if len(self.workers) > 1 or worker != "A" else ""
        self.run.lines.append(Line("user", text, label))
        resp = await client.post(
            "/chat", json={"session_id": self.sid(session), "user_id": self.uid(user), "message": text}
        )
        if resp.status_code == 503 and "credentials" in resp.text:
            raise SystemExit(resp.json()["detail"])
        if resp.status_code != 200:
            self.run.lines.append(Line("note", f"HTTP {resp.status_code}: {resp.json().get('detail')}", label))
            return
        body = resp.json()
        for call in body.get("tool_calls", []):
            self.run.lines.append(Line("note", f"tool call: {call}", label))
        self.run.lines.append(Line("assistant", body["reply"], label))
        ctx = body["context"]
        summary = f"a {ctx['summary_chars']:,}-character summary" if ctx["summary_chars"] else "no summary"
        self.run.lines.append(
            Line(
                "context",
                f"Sent to the model: {len(ctx['window_message_ids'])} earlier messages verbatim, {summary}, "
                f"~{ctx['estimated_tokens']:,} tokens in total.",
                label,
            )
        )

    async def fact(self, key: str, value: str, *, user: str = "sam") -> None:
        client = await self.worker("A")
        await client.put(f"/users/{self.uid(user)}/facts/{key}", json={"value": value})
        self.run.lines.append(Line("note", f"{user}'s `{key}` set to “{value}” (settings page)"))

    async def close(self) -> None:
        for client, runtime in self.workers.values():
            await client.aclose()
            await runtime.stop()  # type: ignore[attr-defined]


# ---- scenarios ---------------------------------------------------------------
# Each returns the settings overrides it needs and drives one conversation.

Scenario = Callable[[Demo], Awaitable[None]]


async def trim_newest(d: Demo) -> None:
    # Real replies run to 300-700 tokens. This budget always fits the first
    # exchange but never all three, so the window has to drop something, and
    # the bug drops the wrong end.
    await d.worker("A", history_token_budget=1000)
    await d.say(
        "Hi! I'm planning a weekend in Lisbon in May with my partner. We love seafood, we don't "
        "mind walking, and we'd like somewhere with a view of the river if possible."
    )
    await d.say(
        "Could you help me book a table for 4 people at 8pm on Friday? A seafood place near the "
        "river would be perfect, and we'd prefer outdoor seating if the weather is good."
    )
    await d.say(
        "Change of plan: my cousins are joining us, so please make the booking for 6 people instead "
        "of 4. Same time and place is fine, and outdoor seating is still preferred."
    )
    await d.say("Quick check: how many people is the booking for now?")


async def stale_session_cache(d: Demo) -> None:
    await d.say("My order number is 4417 and I'd like to change the delivery address.", worker="A")
    await d.say("Sorry, wrong number! It's actually order 9902, not 4417.", worker="B")
    await d.say("Which order number are we talking about?", worker="A")


async def write_read_race(d: Demo) -> None:
    await d.worker("A", write_latency_s=0.5)
    await d.say("Please book me on the 9:40 train from Lisbon to Porto tomorrow morning.")
    await d.say("Make that two tickets.")


async def shared_memory(d: Demo) -> None:
    await d.fact("name", "Alice Moreau", user="alice")
    await d.fact("home_address", "12 Rua das Flores, Lisbon", user="alice")
    await d.fact("favorite_color", "green", user="bob")
    await d.say("Hi, it's Alice. Can you confirm my delivery address?", user="alice", session="alice")
    await d.say("Hi! Do you know my name or where I live?", user="bob", session="bob")


async def stale_facts_cache(d: Demo) -> None:
    await d.fact("shipping_address", "5 Elm St, Springfield")
    await d.say("Where will my parcel be delivered?")
    await d.fact("shipping_address", "88 Harbour Rd, Portland")
    await d.say("I just updated my address in settings. Where will it go now?")


async def summary_gap(d: Demo) -> None:
    await d.worker("A", recent_messages=4)
    await d.say("Hi, I'm Sam and I live in Portland.")
    await d.say("My dog is called Biscuit, he's a beagle.")
    await d.say("I work night shifts, so mornings are bad for deliveries.")
    await d.say("Also, I'm allergic to peanuts.")
    await d.say("Remind me, what's my dog's name, and when shouldn't you schedule deliveries?")


async def concurrent_turns(d: Demo) -> None:
    await d.worker("A")
    await d.worker("B")
    await asyncio.gather(
        d.say("My order number is 4417.", worker="A"),
        d.say("Please cancel it.", worker="B"),
    )


async def split_tool_pair(d: Demo) -> None:
    await d.worker("A", recent_messages=5)
    await d.say("Please look up order 4417 for me.")
    await d.say("Thanks, that's helpful.")
    await d.say("When is it expected to arrive?")
    await d.say("Hello? Are you still there?")


async def tool_output_bloat(d: Demo) -> None:
    # Default budget. Compare the token counts under each reply: with the bug,
    # every lookup's full JSON is re-sent on every later turn.
    await d.say("I move house on December 10th, so nothing can be delivered to this address after December 9th.")
    await d.say("Please look up order 4417.")
    await d.say("Will it arrive before I move?")
    await d.say("Thanks. Remind me, what was the last day you said deliveries can come here?")


SCENARIOS: dict[Bug, tuple[str, Scenario]] = {
    Bug.TRIM_NEWEST: ("A long conversation goes over the token budget.", trim_newest),
    Bug.STALE_SESSION_CACHE: ("Two workers; the user corrects their order number on the second.", stale_session_cache),
    Bug.WRITE_READ_RACE: ("A quick follow-up sent the moment the reply arrives.", write_read_race),
    Bug.SHARED_MEMORY: ("Alice chats, then Bob does.", shared_memory),
    Bug.STALE_FACTS_CACHE: ("The user changes their address in settings mid-conversation.", stale_facts_cache),
    Bug.SUMMARY_GAP: ("A conversation long enough to be summarized.", summary_gap),
    Bug.CONCURRENT_TURNS: ("Two messages sent at the same moment.", concurrent_turns),
    Bug.SPLIT_TOOL_PAIR: ("A conversation continues after the assistant looked up an order.", split_tool_pair),
    Bug.TOOL_OUTPUT_BLOAT: (
        "The user states a constraint, then the assistant looks up an order. Compare the token counts.",
        tool_output_bloat,
    ),
}


# ---- running and writing -------------------------------------------------------


class ErrorLog(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.ERROR)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


async def run_scenario(bug: Bug, scenario: Scenario, buggy: bool) -> tuple[Run, list[str]]:
    errors = ErrorLog()
    log = logging.getLogger("agent_demo")
    log.addHandler(errors)
    settings = replace(Settings.from_env(), bugs=frozenset({bug}) if buggy else frozenset())
    run = Run()
    demo = Demo(settings, run, prefix=f"demo-{uuid.uuid4().hex[:8]}")
    try:
        await scenario(demo)
    finally:
        await demo.close()
        log.removeHandler(errors)
    return run, errors.messages


def render_run(run: Run) -> str:
    out = []
    for line in run.lines:
        tag = f" ({line.worker})" if line.worker else ""
        if line.who == "note":
            out.append(f"> _{line.text}_{tag}")
        elif line.who == "context":
            out.append(f"<sub>{line.text}</sub>")
        else:
            who = "**User**" if line.who == "user" else "**Assistant**"
            text = line.text.replace("\n", "  \n") or "_(empty reply)_"
            out.append(f"{who}{tag}: {text}")
        out.append("")
    return "\n".join(out)


def render(bug: Bug, setup: str, fixed: tuple[Run, list[str]], buggy: tuple[Run, list[str]], model: str) -> str:
    parts = [
        f"# `{bug.value}`: real model output",
        "",
        f"{setup} Model: `{model}`. Run on {datetime.now(UTC):%Y-%m-%d}. Replies are unedited.",
        "",
        "## Fixed",
        "",
        render_run(fixed[0]),
        f"## With `{bug.value}` on",
        "",
        render_run(buggy[0]),
    ]
    if buggy[1]:
        parts += ["API errors logged by the server:", "", *[f"    {m}" for m in buggy[1]], ""]
    return "\n".join(parts)


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", choices=[b.value for b in Bug], action="append", help="run just these scenarios")
    args = parser.parse_args()
    chosen = [b for b in SCENARIOS if not args.only or b.value in args.only]
    model = Settings.from_env().model

    OUT.mkdir(parents=True, exist_ok=True)
    for bug in chosen:
        setup, scenario = SCENARIOS[bug]
        print(f"{bug.value}: fixed ...", flush=True)
        fixed = await run_scenario(bug, scenario, buggy=False)
        print(f"{bug.value}: buggy ...", flush=True)
        buggy = await run_scenario(bug, scenario, buggy=True)
        (OUT / f"{bug.value}.md").write_text(render(bug, setup, fixed, buggy, model), encoding="utf-8")

    index = ["# Real model transcripts", "", "Each file shows one conversation run twice against the real API:", ""]
    index.append("with the correct code, then with one bug switched on. Generated by `scripts/real_model_demo.py`.")
    index.append("")
    for bug, (setup, _) in SCENARIOS.items():
        if (OUT / f"{bug.value}.md").exists():
            index.append(f"- [`{bug.value}`]({bug.value}.md): {setup}")
    (OUT / "README.md").write_text("\n".join(index) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
