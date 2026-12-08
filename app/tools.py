"""The assistant's tools.

One tool, `get_order`, backed by deterministic demo data. Its result is a
realistically verbose JSON document (line items, address, a dozen tracking
events), the kind most order or CRM APIs return. That size is what makes
tool-heavy conversations interesting for context building.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

TOOLS: list[dict] = [
    {
        "name": "get_order",
        "description": (
            "Look up a customer's order by its order number. Returns the status, line items, "
            "shipping address, estimated delivery date and full tracking history. Use it whenever "
            "the user asks about a specific order."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"order_id": {"type": "string", "description": "The order number, digits only, e.g. 4417."}},
            "required": ["order_id"],
            "additionalProperties": False,
        },
        "strict": True,
    }
]

_CARRIER_STEPS = [
    "Label created",
    "Picked up by carrier",
    "Arrived at origin facility",
    "Departed origin facility",
    "In transit",
    "Arrived at regional hub",
    "Processed at regional hub",
    "Departed regional hub",
    "Arrived at local facility",
    "Sorted for delivery",
    "Out for delivery",
    "Delivery attempted: no access to building",
]


def _order(order_id: int) -> dict:
    """Deterministic demo order: the same id always returns the same data."""
    day = 3 + order_id % 20
    return {
        "order_id": str(order_id),
        "status": "in_transit",
        "placed_at": f"2026-11-{day:02d}T09:{order_id % 60:02d}:00Z",
        "estimated_delivery": f"2026-12-{day % 9 + 10:02d}",
        "shipping_address": {
            "name": "Sam Rivera",
            "line1": f"{order_id % 97 + 1} Harbour Road",
            "line2": "Apt 4B",
            "city": "Portland",
            "region": "OR",
            "postal_code": "97205",
            "country": "US",
        },
        "items": [
            {"sku": f"SKU-{order_id}-{i}", "name": name, "quantity": qty, "unit_price": price}
            for i, (name, qty, price) in enumerate(
                [
                    ("Trail running shoes", 1, "129.00"),
                    ("Merino socks (3 pack)", 2, "24.50"),
                    ("Insulated water bottle", 1, "34.00"),
                ]
            )
        ],
        "carrier": {"name": "ParcelCo", "service": "Ground", "tracking_number": f"PC{order_id:08d}US"},
        "tracking_events": [
            {
                "at": f"2026-12-{(day + i // 3) % 28 + 1:02d}T{6 + i % 12:02d}:15:00Z",
                "status": step,
                "location": ["Reno, NV", "Sacramento, CA", "Medford, OR", "Portland, OR"][min(i // 3, 3)],
            }
            for i, step in enumerate(_CARRIER_STEPS)
        ],
        "payment": {"method": "card", "last4": "4242", "total": "212.00", "currency": "USD"},
        "notes": "Leave with building manager if no answer.",
    }


@dataclass
class ToolOutput:
    content: str
    is_error: bool = False


def run_tool(name: str, tool_input: dict) -> ToolOutput:
    if name != "get_order":
        return ToolOutput(f"Unknown tool: {name}", is_error=True)
    raw = str(tool_input.get("order_id", "")).strip().lstrip("#")
    if not re.fullmatch(r"\d{1,9}", raw):
        return ToolOutput(f"'{raw}' is not a valid order number. Order numbers are digits only.", is_error=True)
    order_id = int(raw)
    if order_id % 10 == 0:
        return ToolOutput(f"No order found with number {order_id}.", is_error=True)
    return ToolOutput(json.dumps(_order(order_id), indent=2))


def tool_result_block(tool_use: dict) -> dict:
    out = run_tool(tool_use["name"], tool_use.get("input") or {})
    block = {"type": "tool_result", "tool_use_id": tool_use["id"], "content": out.content}
    if out.is_error:
        block["is_error"] = True
    return block


def render_blocks(blocks: list[dict]) -> str:
    """Readable text for a tool turn: what the summarizer and the history endpoint show."""
    parts = []
    for b in blocks:
        if b.get("type") == "text" and b.get("text"):
            parts.append(b["text"])
        elif b.get("type") == "tool_use":
            parts.append(f"[called {b['name']}({json.dumps(b.get('input') or {})})]")
        elif b.get("type") == "tool_result":
            content = b.get("content")
            if isinstance(content, list):
                content = " ".join(c.get("text", "") for c in content if isinstance(c, dict))
            label = "tool error" if b.get("is_error") else "tool result"
            parts.append(f"[{label}] {content}")
    return "\n".join(parts)
