# Kitchen Display (KDS) for Wolt / Bolt orders

A kitchen tablet screen that receives delivery orders in real time and tracks every **dish** (not the whole order)
on a Kanban board, plus an analytics page for the manager.

![tests](../../actions/workflows/tests.yml/badge.svg)

## Screenshots

Kitchen board (courier countdown, cook per card, undo):

![Kitchen board](docs/board.png)

Analytics page (popular dishes, cook speed, load by hour; 14 days of generated demo data):

![Analytics](docs/analytics.png)

## What it does

- **Real time:** orders from Wolt and Bolt appear on the tablet the moment the venue accepts them (WebSocket).
- **Kanban board with 3 columns:** `Accepted` -> `Cooking` (a cook must be chosen) -> `Done`. Drag a card or use the buttons. A wrong click can be undone.
- **One card per order line** with quantity, modifiers and the customer's note.
- **Courier countdown:** every card shows the time left until the courier comes (yellow at 5 minutes, red when overdue). Finished cards show "ready X before pickup".
- **Analytics page (`/analytics`):** popular dishes, how fast each cook cooks and how long dishes wait before cooking starts, load by hour, share of orders ready before the courier.

## How the analytics stays fair

- Times are **medians**, so one forgotten card does not spoil the numbers.
- Cooks are compared **on the same dish and portion count**, so the cook who gets pizzas is not "slower" than the one who gets fries (needs 5+ samples).
- Impossible times (cooking over 2 h, waiting over 3 h) are excluded and counted.

## Architecture

```
Wolt / Bolt --webhook--> FastAPI --> SQLite (SQLAlchemy)
                            |
                            +--WebSocket "board_changed"--> tablets refetch the board
```

- `src/adapters/` - one file per platform. Everything platform-specific lives here, the rest of the app only knows our own `OrderCreate`.
- Webhooks: signature checked first (HMAC-SHA256, constant-time compare), duplicates are safe (unique `source + external_id`), `200` when we are done with a message, `502` only when a retry can help (Wolt API unreachable).
- Wolt: the webhook has no dishes, so the full order is fetched from the Order API. Only status `PRODUCTION` (accepted by the venue) creates cards; `CREATED` is ignored.

## Honest limitations

- **Wolt** access (webhook secret, Order API token) is issued to partners by Wolt. The adapter follows the public developer docs, but I could not test it against the real API. A local fake Wolt API is included for the demo.
- **Bolt Food** has a partner-only API with no public order schema, so `src/adapters/bolt.py` uses an **assumed format** and is the only file to change when the real one is known.
- Order cancellations and pickup-time updates from the platforms are not handled yet.
- No login: meant for a kitchen's local network.

## Run it

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env            # then fill in secrets (Linux/macOS: cp)
python scripts/init_db.py         # tables + three demo cooks
uvicorn src.main:app
```

Open http://127.0.0.1:8000 (kitchen) and http://127.0.0.1:8000/analytics.

### Demo without Wolt / Bolt

```bash
python scripts/seed_history.py 14     # two weeks of fake finished orders for the analytics page
python scripts/simulate_orders.py     # fake Wolt API + signed Wolt and Bolt webhooks, watch cards appear
```

### Docker

```bash
docker build -t kitchen-display .
docker run -p 8000:8000 --env-file .env -v kds-data:/app/data kitchen-display
```

### Tests

```bash
pytest
```

Covers signatures, Wolt/Bolt mapping, the webhook flow (ignored / accepted / duplicate / retry), the card lifecycle and the analytics maths.

## Settings (`.env`)

| Variable | Meaning |
|---|---|
| `WOLT_CLIENT_SECRET` | secret that signs Wolt webhooks |
| `WOLT_API_BASE_URL`, `WOLT_API_TOKEN` | where and how to fetch the full Wolt order |
| `BOLT_WEBHOOK_SECRET` | secret for Bolt webhooks (assumed format) |
| `KDS_TIMEZONE` | timezone for the "by hour" chart (default `Asia/Baku`) |
| `KDS_DEFAULT_PREP_MINUTES` | estimate for the courier countdown when the platform gives no pickup time (default 15) |

## Stack

Python, FastAPI, WebSocket, SQLAlchemy 2.0, SQLite, pydantic, pytest, Docker, GitHub Actions, vanilla JS.
