"""Fixtures for the black-box suite.

One fake model server and one running app per pytest session. The app is
started with BUG_MODES from the environment, so the same tests are run once
with no bugs and once per bug (blackbox/run_matrix.py does that).

    cd examples/nextjs && npm ci && npm run build && cd ../..
    pytest blackbox                          # fixed version: all pass
    BUG_MODES=shared_memory pytest blackbox  # that bug's test fails
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator

import pytest

from blackbox.targets import TARGETS, Target
from fake_llm import FakeLLMServer

# Small enough that a short test conversation overflows the window.
MAX_HISTORY_MESSAGES = 5


def pytest_configure(config):
    config.addinivalue_line("markers", "catches(bug): the bug this test exists to catch")


def pytest_report_header(config):
    return f"target: {os.getenv('TARGET', 'nextjs')} · bug modes: {os.getenv('BUG_MODES') or 'none (fixed version)'}"


@pytest.fixture(autouse=True)
def _record_target_bug(request):
    """Tag each test in the JUnit XML so run_matrix.py knows which bug it targets."""
    marker = request.node.get_closest_marker("catches")
    if marker:
        request.getfixturevalue("record_property")("catches", marker.args[0])


@pytest.fixture(scope="session")
def fake() -> Iterator[FakeLLMServer]:
    with FakeLLMServer() as server:
        yield server


@pytest.fixture(scope="session")
def app(fake: FakeLLMServer, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Target]:
    target_cls = TARGETS[os.getenv("TARGET", "nextjs")]
    target = target_cls(
        openai_base_url=fake.openai_base_url,
        db_path=tmp_path_factory.mktemp("blackbox") / "chat.db",
        bug_modes=os.getenv("BUG_MODES", ""),
        max_history_messages=MAX_HISTORY_MESSAGES,
    )
    yield target
    target.stop()


@pytest.fixture(autouse=True)
def _fresh_recording(fake: FakeLLMServer) -> None:
    fake.reset()


@pytest.fixture
def new_id() -> Callable[[str], str]:
    """Unique session and user ids, so tests sharing one running app never collide."""
    return lambda prefix: f"{prefix}-{uuid.uuid4().hex[:8]}"
