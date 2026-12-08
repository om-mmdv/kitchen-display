"""Wolt adapter.

How Wolt tells us about an order (from the public Wolt developer docs):
  1. Wolt sends a webhook 'order.notification'. It is signed (HMAC-SHA256 of the body, hex, header WOLT-SIGNATURE).
  2. Status CREATED = a new order arrived. Status PRODUCTION = the venue staff ACCEPTED it in the Wolt Merchant app.
  3. The webhook has no dishes. We fetch the full order with the Order API and a bearer token.

We create the order on our board only at step 2, which is exactly 'accepted in Wolt'.
"""
import json
from dataclasses import dataclass
from typing import Optional

import requests

from src import config
from src.adapters.common import clamp_quantity, signature_matches, trim
from src.schemas import ItemIn, OrderCreate


class WoltApiError(Exception):
    """We could not get the full order from Wolt (network, token, unknown order...)."""


@dataclass
class Notification:
    id: str
    type: str
    order_id: str
    status: Optional[str]


def verify_signature(body: bytes, signature: Optional[str], secret: str) -> bool:
    """Check WOLT-SIGNATURE. Wolt signs the compact JSON, so we accept the raw body or its compact form."""
    if signature_matches(body, signature, secret):
        return True
    try:
        compact = json.dumps(json.loads(body), separators=(",", ":"), ensure_ascii=False).encode()
    except ValueError:
        return False
    return compact != body and signature_matches(compact, signature, secret)


def parse_notification(payload: dict) -> Notification:
    order = payload.get("order") or {}
    # The docs summary does not say where the status sits, so we look in the likely places.
    status = order.get("status") or order.get("order_status") or payload.get("status") or ""
    return Notification(
        id=str(payload.get("id", "")),
        type=str(payload.get("type", "")),
        order_id=str(order.get("id", "")),
        status=str(status).upper() or None,
    )


def accepted_by_venue(notification: Notification) -> bool:
    """True when this webhook means 'the venue accepted the order' (status PRODUCTION)."""
    return notification.type == "order.notification" and notification.status == "PRODUCTION" and bool(notification.order_id)


def fetch_order(order_id: str) -> dict:
    """Download the full order from the Wolt Order API."""
    base_url = config.wolt_api_base_url()
    if not base_url:
        raise WoltApiError("WOLT_API_BASE_URL is not set")
    try:
        response = requests.get(
            f"{base_url}/v2/orders/{order_id}",
            headers={"Authorization": f"Bearer {config.wolt_api_token()}"},
            timeout=10,
        )
    except requests.RequestException as error:
        raise WoltApiError(f"Wolt API is unreachable: {type(error).__name__}")
    if response.status_code != 200:
        raise WoltApiError(f"Wolt API answered {response.status_code}")
    try:
        return response.json()
    except ValueError:
        raise WoltApiError("Wolt API answered with something that is not JSON")


def _options_text(item: dict) -> Optional[str]:
    """Wolt has no comment per dish. Its 'options' (modifiers) are what the kitchen must see, e.g. 'Sauce: Garlic'."""
    parts = []
    for option in item.get("options") or []:
        name, value = option.get("name"), option.get("value")
        if name and value:
            parts.append(f"{name}: {value}")
        elif name or value:
            parts.append(str(name or value))
    return trim(", ".join(parts), 300)


def to_order_create(wolt_order: dict) -> OrderCreate:
    """Convert a full Wolt order into our own format."""
    items = [
        ItemIn(
            name=trim(item.get("name"), 200) or "Unnamed item",
            quantity=clamp_quantity(item.get("count", 1)),
            comment=_options_text(item),
        )
        for item in wolt_order.get("items") or []
    ]
    return OrderCreate(
        source="wolt",
        external_id=str(wolt_order["id"]),
        customer_name=trim(wolt_order.get("consumer_name"), 100),
        note=trim(wolt_order.get("consumer_comment"), 500),
        pickup_at=wolt_order.get("pickup_eta"),       # when the courier comes; None means we estimate it
        items=items,
    )
