import json

import pytest

from src.adapters import bolt, wolt
from src.adapters.common import clamp_quantity, sign, signature_matches, trim

SECRET = "s3cret"


def test_signature_roundtrip():
    body = b'{"a":1}'
    assert signature_matches(body, sign(body, SECRET), SECRET)


def test_signature_rejects_wrong_empty_and_missing():
    body = b'{"a":1}'
    assert not signature_matches(body, sign(body, "other"), SECRET)
    assert not signature_matches(body, None, SECRET)
    assert not signature_matches(body, sign(body, SECRET), "")      # no secret configured: reject everything


def test_wolt_accepts_pretty_printed_body_signed_as_compact_json():
    payload = {"type": "order.notification", "order": {"id": "1"}}
    compact = json.dumps(payload, separators=(",", ":")).encode()
    pretty = json.dumps(payload, indent=2).encode()
    assert wolt.verify_signature(pretty, sign(compact, SECRET), SECRET)


def test_clamp_and_trim():
    assert clamp_quantity(0) == 1
    assert clamp_quantity(5000) == 100
    assert clamp_quantity("abc") == 1
    assert trim("  ", 10) is None
    assert trim("abcdef", 3) == "abc"


@pytest.mark.parametrize("status,expected", [("PRODUCTION", True), ("CREATED", False), (None, False)])
def test_wolt_only_production_counts_as_accepted(status, expected):
    order = {"id": "w1"}
    if status:
        order["status"] = status
    note = wolt.parse_notification({"id": "n", "type": "order.notification", "order": order})
    assert wolt.accepted_by_venue(note) is expected


def test_wolt_other_notification_types_are_ignored():
    note = wolt.parse_notification({"type": "something.else", "order": {"id": "w1", "status": "PRODUCTION"}})
    assert not wolt.accepted_by_venue(note)


def test_wolt_order_mapping():
    order = wolt.to_order_create({
        "id": "w1", "consumer_name": "Aysel", "consumer_comment": "No onions", "pickup_eta": "2026-12-08T12:30:00Z",
        "items": [{"name": "Burger", "count": 2, "options": [{"name": "Sauce", "value": "Garlic"}]}],
    })
    assert order.source == "wolt" and order.external_id == "w1"
    assert order.note == "No onions"
    assert order.items[0].quantity == 2
    assert order.items[0].comment == "Sauce: Garlic"


def test_bolt_order_mapping():
    order = bolt.to_order_create({"order_id": 77, "items": [{"name": "Pizza", "quantity": 1, "comment": "well done"}]})
    assert order.source == "bolt" and order.external_id == "77"
    assert order.items[0].comment == "well done"
