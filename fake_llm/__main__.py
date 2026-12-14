"""Run the fake model server on its own: python -m fake_llm --port 8787"""

from __future__ import annotations

import argparse

import uvicorn

from .server import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    print(f"OpenAI base URL:    http://{args.host}:{args.port}/v1")
    print(f"Anthropic base URL: http://{args.host}:{args.port}")
    print(f"Recorded calls:     http://{args.host}:{args.port}/_fake/calls")
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
