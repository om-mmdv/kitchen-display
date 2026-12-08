"""Bolt Food adapter. ASSUMED FORMAT, to be replaced.

Bolt's real integration is for partners only (it needs an integrator id and a secret issued by Bolt) and its order
format is on Bolt's developer portal, which is not public. So the format below is OUR ASSUMPTION, kept in one place:
when real documentation is available, only this file has to change.

Assumed webhook body:
  {"order_id": "...", "customer_name": "...", "note": "...", "pickup_at": "2026-12-08T12:30:00Z",
   "items": [{"name": "...", "quantity": 2, "comment": "..."}]}
Assumed signature: header X-Bolt-Signature = HMAC-SHA256 of the raw body (hex).
"""
from typing import Optional

from src.adapters.common import clamp_quantity, signature_matches, trim
from src.schemas import ItemIn, OrderCreate


def verify_signature(body: bytes, signature: Optional[str], secret: str) -> bool:
    return signature_matches(body, signature, secret)


def to_order_create(payload: dict) -> OrderCreate:
    items = [
        ItemIn(
            name=trim(item.get("name"), 200) or "Unnamed item",
            quantity=clamp_quantity(item.get("quantity", 1)),
            comment=trim(item.get("comment"), 300),
        )
        for item in payload.get("items") or []
    ]
    return OrderCreate(
        source="bolt",
        external_id=str(payload["order_id"]),
        customer_name=trim(payload.get("customer_name"), 100),
        note=trim(payload.get("note"), 500),
        pickup_at=payload.get("pickup_at"),
        items=items,
    )
