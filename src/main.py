"""Kitchen display service."""
import json
import logging
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from sqlalchemy.orm import Session

from src import analytics, config, service
from src.adapters import bolt, wolt
from src.database import get_db, init_db
from src.models import utcnow
from src.realtime import hub
from src.schemas import MoveIn
from src.statuses import TransitionError

log = logging.getLogger("kitchen")
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
BOARD_CHANGED = {"type": "board_changed"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Kitchen Display", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def kitchen_screen() -> FileResponse:
    """The page that runs on the kitchen tablet."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/analytics", include_in_schema=False)
def analytics_page() -> FileResponse:
    """The analytics page (popular dishes, cook speed, load by hour)."""
    return FileResponse(STATIC_DIR / "analytics.html")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    """Tablets connect here and wait. We never read anything useful from them."""
    await hub.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(websocket)


# ---------- the board ----------

@app.get("/api/cooks")
def get_cooks(db: Session = Depends(get_db)) -> list:
    return [{"id": cook.id, "name": cook.name} for cook in service.list_cooks(db)]


@app.get("/api/board")
def get_board(db: Session = Depends(get_db)) -> list:
    """Every card (dish) on the board."""
    return [service.item_to_dict(card) for card in service.list_cards(db)]


@app.get("/api/analytics")
def get_analytics(days: int = Query(7, ge=1, le=365), db: Session = Depends(get_db)) -> dict:
    """Numbers for the analytics page: the last `days` days."""
    rows = service.analytics_rows(db, utcnow() - timedelta(days=days))
    result = analytics.compute(rows, analytics.local_timezone())
    result["days"] = days
    return result


@app.post("/api/items/{item_id}/move")
async def move_item(item_id: int, body: MoveIn, db: Session = Depends(get_db)) -> dict:
    try:
        item = service.move_item(db, item_id, body.status, body.cook_id)
    except service.ItemNotFound:
        raise HTTPException(status_code=404, detail="Card not found")
    except TransitionError as error:
        raise HTTPException(status_code=409, detail=str(error))
    await hub.broadcast(BOARD_CHANGED)          # every tablet refreshes at once
    return service.item_to_dict(item)


# ---------- webhooks from the platforms ----------
# Rules for every webhook: check the signature first, answer 200 when we are done with the message
# (the platform stops retrying), answer 5xx only when a retry can help (for example Wolt was unreachable).

@app.post("/webhooks/wolt")
async def wolt_webhook(
    request: Request,
    db: Session = Depends(get_db),
    wolt_signature: Optional[str] = Header(default=None),    # header WOLT-SIGNATURE
) -> dict:
    body = await request.body()
    if not wolt.verify_signature(body, wolt_signature, config.wolt_client_secret()):
        raise HTTPException(status_code=401, detail="Invalid signature")

    try:
        payload = json.loads(body)
    except ValueError:
        raise HTTPException(status_code=400, detail="Body is not JSON")

    notification = wolt.parse_notification(payload)
    if not wolt.accepted_by_venue(notification):
        return {"status": "ignored"}            # for example CREATED: not accepted yet, so nothing to cook

    try:
        full_order = await run_in_threadpool(wolt.fetch_order, notification.order_id)   # blocking call, so off the event loop
    except wolt.WoltApiError as error:
        log.error("Wolt order %s: %s", notification.order_id, error)
        raise HTTPException(status_code=502, detail="Could not fetch the order from Wolt")   # Wolt will retry

    try:
        data = wolt.to_order_create(full_order)
    except (KeyError, ValueError, TypeError, ValidationError) as error:
        log.error("Wolt order %s cannot be read: %s", notification.order_id, error)
        return {"status": "ignored", "reason": "unreadable order"}     # a retry would not help

    _, created = service.create_order(db, data)
    if created:
        await hub.broadcast(BOARD_CHANGED)
    return {"status": "accepted" if created else "duplicate"}


@app.post("/webhooks/bolt")
async def bolt_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_bolt_signature: Optional[str] = Header(default=None),   # ASSUMED header, see adapters/bolt.py
) -> dict:
    body = await request.body()
    if not bolt.verify_signature(body, x_bolt_signature, config.bolt_webhook_secret()):
        raise HTTPException(status_code=401, detail="Invalid signature")

    try:
        data = bolt.to_order_create(json.loads(body))
    except (KeyError, ValueError, TypeError, ValidationError) as error:
        log.error("Bolt order cannot be read: %s", error)
        return {"status": "ignored", "reason": "unreadable order"}

    _, created = service.create_order(db, data)
    if created:
        await hub.broadcast(BOARD_CHANGED)
    return {"status": "accepted" if created else "duplicate"}
