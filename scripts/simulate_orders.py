"""Pretend to be Wolt and Bolt: send signed webhooks to the kitchen server.

Wolt: a small FAKE Wolt API runs inside this script (port 9000). Like the real flow, the server gets a short
webhook first and then fetches the full order from that API.
Start the kitchen server first. Stop this script with Ctrl+C."""
import json
import os
import random
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.adapters.common import sign

load_dotenv()
SERVER = "http://127.0.0.1:8000"
FAKE_WOLT_PORT = 9000
WOLT_SECRET = os.environ.get("WOLT_CLIENT_SECRET", "")
BOLT_SECRET = os.environ.get("BOLT_WEBHOOK_SECRET", "")
API_TOKEN = os.environ.get("WOLT_API_TOKEN", "")
if not (WOLT_SECRET and BOLT_SECRET and API_TOKEN):
    sys.exit("Missing WOLT_CLIENT_SECRET, BOLT_WEBHOOK_SECRET or WOLT_API_TOKEN in the .env file.")

MENU = ["Chicken burger", "Cheeseburger", "French fries", "Margherita pizza", "Pepperoni pizza",
        "Caesar salad", "Chicken wings", "Pasta carbonara", "Lahmacun", "Chicken kebab"]
NAMES = ["Aysel", "Rauf", "Nigar", "Elvin", "Leyla", "Tural", "Sevinc"]
OPTIONS = [[], [], [{"name": "Sauce", "value": "Garlic", "count": 1}], [{"name": "Remove", "value": "onion", "count": 1}],
           [{"name": "Spice level", "value": "mild", "count": 1}]]

WOLT_ORDERS = {}   # the fake Wolt "database": order id -> full order


class FakeWoltApi(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Authorization") != f"Bearer {API_TOKEN}":
            self.send_response(401)
            self.end_headers()
            return
        order = WOLT_ORDERS.get(self.path.rsplit("/", 1)[-1])
        if order is None:
            self.send_response(404)
            self.end_headers()
            return
        body = json.dumps(order).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", FAKE_WOLT_PORT), FakeWoltApi).serve_forever, daemon=True).start()


def send_wolt_order():
    order_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    WOLT_ORDERS[order_id] = {
        "id": order_id,
        "venue": {"id": "demo-venue"},
        "order_status": "production",
        "created_at": now.isoformat(),
        "pickup_eta": (now + timedelta(minutes=random.randint(8, 20))).isoformat(),
        "consumer_name": random.choice(NAMES),
        "consumer_comment": random.choice([None, "Ring the bell", "No cutlery please"]),
        "items": [
            {"id": uuid.uuid4().hex[:8], "name": random.choice(MENU), "count": random.randint(1, 3), "options": random.choice(OPTIONS)}
            for _ in range(random.randint(1, 3))
        ],
    }

    def notify(status):
        payload = {"id": str(uuid.uuid4()), "type": "order.notification",
                   "order": {"id": order_id, "venue_id": "demo-venue", "status": status}}
        body = json.dumps(payload, separators=(",", ":")).encode()      # compact JSON, like Wolt
        response = requests.post(f"{SERVER}/webhooks/wolt", data=body, timeout=10,
                                 headers={"Content-Type": "application/json", "WOLT-SIGNATURE": sign(body, WOLT_SECRET)})
        print("wolt", status, response.status_code, response.text)

    notify("CREATED")                       # a new order arrived: the kitchen must not cook yet
    time.sleep(random.randint(2, 4))
    notify("PRODUCTION")                    # the venue accepted it: now it appears on the board
    if random.random() < 0.2:
        notify("PRODUCTION")                # Wolt sometimes repeats a webhook: we must not create a second order


def send_bolt_order():
    payload = {
        "order_id": f"bolt-{uuid.uuid4().hex[:8]}",
        "customer_name": random.choice(NAMES),
        "note": random.choice([None, "Leave at the door"]),
        "items": [
            {"name": random.choice(MENU), "quantity": random.randint(1, 3), "comment": random.choice([None, None, "no onion", "extra sauce"])}
            for _ in range(random.randint(1, 3))
        ],
    }
    body = json.dumps(payload).encode()
    response = requests.post(f"{SERVER}/webhooks/bolt", data=body, timeout=10,
                             headers={"Content-Type": "application/json", "X-Bolt-Signature": sign(body, BOLT_SECRET)})
    print("bolt", response.status_code, response.text)


while True:
    random.choice([send_wolt_order, send_bolt_order])()
    time.sleep(random.randint(3, 7))
