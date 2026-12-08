import json

from src.adapters import wolt
from src.adapters.common import sign
from tests.conftest import BOLT_SECRET, WOLT_SECRET


def post_signed(client, url, payload, secret, header):
    body = json.dumps(payload, separators=(",", ":")).encode()
    return client.post(url, content=body, headers={header: sign(body, secret), "Content-Type": "application/json"})


def wolt_hook(client, order_id="w1", status="PRODUCTION"):
    payload = {"id": "n-" + order_id + status, "type": "order.notification", "order": {"id": order_id, "status": status}}
    return post_signed(client, "/webhooks/wolt", payload, WOLT_SECRET, "WOLT-SIGNATURE")


def fake_wolt_api(monkeypatch, items=None):
    full = {"id": "w1", "consumer_name": "Aysel", "items": items or [{"name": "Burger", "count": 2}]}
    monkeypatch.setattr(wolt, "fetch_order", lambda order_id: {**full, "id": order_id})


def board(client):
    return client.get("/api/board").json()


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_wolt_rejects_bad_signature(client):
    response = client.post("/webhooks/wolt", json={"type": "order.notification"}, headers={"WOLT-SIGNATURE": "nope"})
    assert response.status_code == 401


def test_wolt_created_is_ignored_production_is_accepted(client, monkeypatch):
    fake_wolt_api(monkeypatch)
    assert wolt_hook(client, status="CREATED").json() == {"status": "ignored"}
    assert board(client) == []
    assert wolt_hook(client, status="PRODUCTION").json() == {"status": "accepted"}
    cards = board(client)
    assert len(cards) == 1 and cards[0]["status"] == "new" and cards[0]["quantity"] == 2


def test_wolt_duplicate_does_not_create_a_second_card(client, monkeypatch):
    fake_wolt_api(monkeypatch)
    wolt_hook(client)
    assert wolt_hook(client).json() == {"status": "duplicate"}
    assert len(board(client)) == 1


def test_wolt_api_down_answers_502_so_wolt_retries(client, monkeypatch):
    def broken(order_id):
        raise wolt.WoltApiError("down")
    monkeypatch.setattr(wolt, "fetch_order", broken)
    assert wolt_hook(client).status_code == 502
    assert board(client) == []


def test_each_order_line_becomes_its_own_card(client, monkeypatch):
    fake_wolt_api(monkeypatch, items=[{"name": "Burger", "count": 1}, {"name": "Fries", "count": 3}])
    wolt_hook(client)
    assert sorted(card["dish"] for card in board(client)) == ["Burger", "Fries"]


def test_bolt_webhook(client):
    payload = {"order_id": "b1", "items": [{"name": "Pizza", "quantity": 1}]}
    assert post_signed(client, "/webhooks/bolt", payload, BOLT_SECRET, "X-Bolt-Signature").json() == {"status": "accepted"}
    assert post_signed(client, "/webhooks/bolt", payload, BOLT_SECRET, "X-Bolt-Signature").json() == {"status": "duplicate"}
    assert post_signed(client, "/webhooks/bolt", payload, "wrong", "X-Bolt-Signature").status_code == 401


def test_bolt_unreadable_order_is_acknowledged_not_retried(client):
    response = post_signed(client, "/webhooks/bolt", {"no_id": True}, BOLT_SECRET, "X-Bolt-Signature")
    assert response.status_code == 200 and response.json()["status"] == "ignored"


def test_card_lifecycle(client, cook):
    post_signed(client, "/webhooks/bolt", {"order_id": "b1", "items": [{"name": "Pizza"}]}, BOLT_SECRET, "X-Bolt-Signature")
    card_id = board(client)[0]["id"]

    # cooking needs a cook
    assert client.post(f"/api/items/{card_id}/move", json={"status": "cooking"}).status_code == 409
    started = client.post(f"/api/items/{card_id}/move", json={"status": "cooking", "cook_id": cook.id}).json()
    assert started["status"] == "cooking" and started["cook"] == "Anar" and started["started_at"]

    # a wrong click can be undone
    undone = client.post(f"/api/items/{card_id}/move", json={"status": "new"}).json()
    assert undone["cook"] is None and undone["started_at"] is None

    client.post(f"/api/items/{card_id}/move", json={"status": "cooking", "cook_id": cook.id})
    done = client.post(f"/api/items/{card_id}/move", json={"status": "done"}).json()
    assert done["finished_at"]

    # a finished dish cannot move any more
    assert client.post(f"/api/items/{card_id}/move", json={"status": "cooking", "cook_id": cook.id}).status_code == 409


def test_new_cannot_jump_straight_to_done(client):
    post_signed(client, "/webhooks/bolt", {"order_id": "b1", "items": [{"name": "Pizza"}]}, BOLT_SECRET, "X-Bolt-Signature")
    assert client.post(f"/api/items/{board(client)[0]['id']}/move", json={"status": "done"}).status_code == 409


def test_unknown_card_is_404(client):
    assert client.post("/api/items/999/move", json={"status": "cooking", "cook_id": 1}).status_code == 404


def test_analytics_endpoint_on_empty_and_filled_database(client, cook):
    assert client.get("/api/analytics?days=7").json()["kpi"]["orders"] == 0
    post_signed(client, "/webhooks/bolt", {"order_id": "b1", "items": [{"name": "Pizza", "quantity": 2}]}, BOLT_SECRET, "X-Bolt-Signature")
    result = client.get("/api/analytics?days=1").json()
    assert result["popular_dishes"][0]["dish"] == "Pizza" and result["popular_dishes"][0]["quantity"] == 2
    assert client.get("/api/analytics?days=0").status_code == 422


def test_pages_are_served(client):
    assert "KITCHEN" in client.get("/").text
    assert "ANALYTICS" in client.get("/analytics").text
