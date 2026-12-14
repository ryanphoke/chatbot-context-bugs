"""How the black-box tests reach the app under test.

The tests only need two things from an app: "send a chat message as this user in
this session" and "store a fact about this user". A Target wraps those two calls.
Porting the suite to a client's chatbot means writing one small Target for their
endpoints and starting their app with its model SDK pointed at the fake server.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Protocol

import httpx

REPO = Path(__file__).resolve().parent.parent
NEXTJS_DIR = REPO / "examples" / "nextjs"


class Target(Protocol):
    def chat(self, session_id: str, user_id: str, message: str) -> httpx.Response: ...
    def set_fact(self, user_id: str, key: str, value: str) -> None: ...
    def stop(self) -> None: ...


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class NextjsTarget:
    """examples/nextjs, started with `next start` (run `npm run build` there first)."""

    def __init__(self, *, openai_base_url: str, db_path: Path, bug_modes: str, max_history_messages: int):
        if not (NEXTJS_DIR / ".next" / "BUILD_ID").exists():
            raise RuntimeError("examples/nextjs is not built. Run `npm ci && npm run build` in examples/nextjs.")
        self.port = _free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        env = os.environ | {
            "OPENAI_BASE_URL": openai_base_url,
            "OPENAI_API_KEY": "test-key",
            "DB_PATH": str(db_path),
            "BUG_MODES": bug_modes,
            "MAX_HISTORY_MESSAGES": str(max_history_messages),
            "NEXT_TELEMETRY_DISABLED": "1",
            "NODE_NO_WARNINGS": "1",
        }
        next_bin = NEXTJS_DIR / "node_modules" / "next" / "dist" / "bin" / "next"
        self.log_path = db_path.with_suffix(".log")
        self._log = self.log_path.open("w", encoding="utf-8")
        self.proc = subprocess.Popen(
            ["node", str(next_bin), "start", "-p", str(self.port), "-H", "127.0.0.1"],
            cwd=NEXTJS_DIR,
            env=env,
            stdout=self._log,
            stderr=subprocess.STDOUT,
        )
        self.client = httpx.Client(base_url=self.base_url, timeout=30)
        self._wait_until_up()

    def _wait_until_up(self) -> None:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"next start exited early; see {self.log_path}")
            try:
                if self.client.get("/").status_code == 200:
                    return
            except httpx.TransportError:
                pass
            time.sleep(0.2)
        raise RuntimeError(f"next start did not come up within 60 s; see {self.log_path}")

    def chat(self, session_id: str, user_id: str, message: str) -> httpx.Response:
        return self.client.post("/api/chat", json={"session_id": session_id, "user_id": user_id, "message": message})

    def set_fact(self, user_id: str, key: str, value: str) -> None:
        resp = self.client.put(f"/api/users/{user_id}/facts/{key}", json={"value": value})
        assert resp.status_code == 200, resp.text

    def stop(self) -> None:
        self.client.close()
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self._log.close()


TARGETS = {"nextjs": NextjsTarget}


def describe_failure_log(target: object) -> str:
    log = getattr(target, "log_path", None)
    if log and Path(log).exists():
        tail = Path(log).read_text(encoding="utf-8", errors="replace").splitlines()[-15:]
        return "\nApp log (last lines):\n" + "\n".join(tail)
    return ""


if __name__ == "__main__":  # pragma: no cover
    sys.exit("Import this module from the black-box tests; see blackbox/README.md.")
