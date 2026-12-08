"""Shared fixtures.

Tests run against a real PostgreSQL (docker compose up -d). Claude is
replaced by tests.fakes.FakeLLM.

Bug modes come from the BUG_MODES env var, so the same suite is run once
with no bugs (everything passes) and once per bug (its test fails):

    pytest                              # fixed version
    BUG_MODES=trim_newest pytest        # one bug switched on
    python scripts/bug_zoo.py           # every mode, summarized as a matrix
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace

import asyncpg
import httpx
import pytest

from app.config import Bug, Settings, parse_bugs
from app.main import create_app
from app.store import SCHEMA_PATH
from tests.fakes import FakeLLM

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5434/agent_demo"
)
ACTIVE_BUGS = parse_bugs(os.getenv("BUG_MODES"))


def pytest_configure(config):
    config.addinivalue_line("markers", "catches(bug): the bug-zoo bug this test exists to catch")


def pytest_report_header(config):
    names = ", ".join(sorted(b.value for b in ACTIVE_BUGS)) or "none (fixed version)"
    return f"bug modes: {names}"


@dataclass
class Worker:
    """One running app instance, like one uvicorn worker process."""

    client: httpx.AsyncClient
    llm: FakeLLM
    settings: Settings

    async def chat(self, session_id: str, user_id: str, message: str) -> dict:
        resp = await self.client.post(
            "/chat", json={"session_id": session_id, "user_id": user_id, "message": message}
        )
        assert resp.status_code == 200, resp.text
        return resp.json()

    async def set_fact(self, user_id: str, key: str, value: str) -> None:
        resp = await self.client.put(f"/users/{user_id}/facts/{key}", json={"value": value})
        assert resp.status_code == 200, resp.text


@pytest.fixture(autouse=True)
def _record_target_bug(request):
    """Tag each bug-zoo test in the JUnit XML so scripts/bug_zoo.py can build its matrix."""
    marker = request.node.get_closest_marker("catches")
    if marker:
        request.getfixturevalue("record_property")("catches", marker.args[0].value)


@pytest.fixture
async def clean_db():
    conn = await asyncpg.connect(TEST_DATABASE_URL)
    try:
        await conn.execute(SCHEMA_PATH.read_text())
        await conn.execute("TRUNCATE sessions, messages, session_summaries, facts RESTART IDENTITY CASCADE")
    finally:
        await conn.close()


@pytest.fixture
async def make_worker(clean_db):
    """Factory: start an app instance with the active bug modes plus overrides."""
    started = []

    async def _make(**overrides) -> Worker:
        settings = replace(Settings(database_url=TEST_DATABASE_URL, bugs=ACTIVE_BUGS), **overrides)
        llm = FakeLLM()
        app = create_app(settings, llm)
        runtime = app.state.runtime
        await runtime.start()
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        started.append((client, runtime))
        return Worker(client, llm, settings)

    yield _make

    for client, runtime in started:
        await client.aclose()
        await runtime.stop()


@pytest.fixture
async def worker(make_worker) -> Worker:
    return await make_worker()


@pytest.fixture
def active_bugs() -> frozenset[Bug]:
    return ACTIVE_BUGS
