"""Business logic: create orders, move dishes (cards) between statuses, list the board."""
import os
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from src import statuses
from src.analytics import Row
from src.models import Cook, Dish, DishAlias, ItemStatusChange, Order, OrderItem, utcnow
from src.schemas import OrderCreate


# If the platform does not tell us when the courier comes, we assume the order must be ready this many minutes after acceptance.
DEFAULT_PREP_MINUTES = int(os.environ.get("KDS_DEFAULT_PREP_MINUTES", "15"))


class ItemNotFound(Exception):
    pass


def _to_utc(value: datetime) -> datetime:
    """Always store times in UTC (a time sent with +04:00 would otherwise be saved with the wrong clock)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def normalize(name: str) -> str:
    """'  Chicken   BURGER ' -> 'chicken burger'"""
    return " ".join(name.casefold().split())


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    """Times come back from SQLite without a time zone. They are UTC, so say so."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _iso(value: Optional[datetime]) -> Optional[str]:
    """Times are stored as UTC. Mark them as UTC so the browser converts them correctly."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def item_to_dict(item: OrderItem) -> dict:
    """The shape of one card that the tablet receives."""
    order = item.order
    return {
        "id": item.id,
        "order_id": order.id,
        "order_number": order.display_number,
        "source": order.source,
        "customer_name": order.customer_name,
        "order_note": order.note,
        "dish": item.dish.name,
        "name": item.name,
        "quantity": item.quantity,
        "comment": item.comment,
        "status": item.status,
        "cook_id": item.cook_id,
        "cook": item.cook.name if item.cook else None,
        "accepted_at": _iso(order.accepted_at),
        "started_at": _iso(item.started_at),
        "finished_at": _iso(item.finished_at),
        "pickup_at": _iso(order.pickup_at),
        "pickup_estimated": not order.pickup_from_platform,
        "order_items_total": len(order.items),
        "order_items_done": sum(1 for i in order.items if i.status == statuses.DONE),
    }


def _find_order(db: Session, source: str, external_id: str) -> Optional[Order]:
    return db.scalars(select(Order).where(Order.source == source, Order.external_id == external_id)).first()


def _resolve_dish(db: Session, source: str, name: str) -> Dish:
    """Find the dish of our menu for a name sent by a platform (alias, then name, else create it)."""
    key = normalize(name)
    alias = db.scalars(select(DishAlias).where(DishAlias.source == source, DishAlias.alias_key == key)).first()
    if alias:
        return db.get(Dish, alias.dish_id)
    dish = db.scalars(select(Dish).where(Dish.key == key)).first()
    if dish:
        return dish
    dish = Dish(key=key, name=name.strip())
    db.add(dish)
    db.flush()
    return dish


def create_order(db: Session, data: OrderCreate) -> Tuple[Order, bool]:
    """Save an accepted order. Returns (order, created). A repeated external_id is not an error."""
    existing = _find_order(db, data.source, data.external_id)
    if existing:
        return existing, False

    accepted_at = _to_utc(data.accepted_at) if data.accepted_at else utcnow()
    pickup_at = _to_utc(data.pickup_at) if data.pickup_at else accepted_at + timedelta(minutes=DEFAULT_PREP_MINUTES)

    try:
        items = [
            OrderItem(
                dish=_resolve_dish(db, data.source, i.name),
                name=i.name,
                quantity=i.quantity,
                comment=i.comment,
                status=statuses.NEW,
                history=[ItemStatusChange(from_status=None, to_status=statuses.NEW)],
            )
            for i in data.items
        ]
        order = Order(
            source=data.source,
            external_id=data.external_id,
            display_number="",
            customer_name=data.customer_name,
            note=data.note,
            accepted_at=accepted_at,
            pickup_at=pickup_at,
            pickup_from_platform=data.pickup_at is not None,
            items=items,
        )
        db.add(order)
        db.flush()                                                          # gives the order its id
        order.display_number = f"{data.source[0].upper()}{order.id:04d}"    # e.g. W0007
        db.commit()
    except IntegrityError:                    # two identical webhooks at the same moment
        db.rollback()
        return _find_order(db, data.source, data.external_id), False
    return order, True


def move_item(db: Session, item_id: int, target: str, cook_id: Optional[int]) -> OrderItem:
    item = db.get(OrderItem, item_id)
    if item is None:
        raise ItemNotFound(item_id)

    statuses.check_move(item.status, target, cook_id)
    now = utcnow()

    if target == statuses.COOKING:
        cook = db.get(Cook, cook_id)
        if cook is None or not cook.active:
            raise statuses.TransitionError("this cook does not exist or is not active")
        item.cook_id = cook.id
        item.started_at = now
    elif target == statuses.NEW:             # undo: the cook is released, the timer is reset
        item.cook_id = None
        item.started_at = None
    elif target == statuses.DONE:
        item.finished_at = now

    item.history.append(ItemStatusChange(from_status=item.status, to_status=target, cook_id=item.cook_id))
    item.status = target

    # The order is complete when all of its dishes are done.
    item.order.completed_at = now if all(i.status == statuses.DONE for i in item.order.items) else None
    db.commit()
    return item


def list_cards(db: Session, done_limit: int = 30) -> List[OrderItem]:
    """All open cards (the most urgent pickup first) plus the most recently finished ones."""
    open_cards = db.scalars(
        select(OrderItem).join(Order).where(OrderItem.status != statuses.DONE).order_by(Order.pickup_at, OrderItem.id)
    ).all()
    done_cards = db.scalars(
        select(OrderItem).where(OrderItem.status == statuses.DONE).order_by(OrderItem.finished_at.desc()).limit(done_limit)
    ).all()
    return list(open_cards) + list(done_cards)


def list_cooks(db: Session) -> List[Cook]:
    return list(db.scalars(select(Cook).where(Cook.active.is_(True)).order_by(Cook.name)))


def analytics_rows(db: Session, since: datetime) -> List[Row]:
    """Every dish card of orders accepted since `since`, as plain rows for the analytics."""
    statement = (
        select(OrderItem)
        .join(Order)
        .where(Order.accepted_at >= since.replace(tzinfo=None))      # stored as naive UTC
        .options(joinedload(OrderItem.order), joinedload(OrderItem.dish), joinedload(OrderItem.cook))
    )
    rows = []
    for item in db.scalars(statement).unique():
        order = item.order
        rows.append(Row(
            order_id=order.id,
            dish=item.dish.name,
            quantity=item.quantity,
            cook=item.cook.name if item.cook else None,
            accepted_at=_aware(order.accepted_at),
            started_at=_aware(item.started_at),
            finished_at=_aware(item.finished_at),
            pickup_at=_aware(order.pickup_at),
            order_completed_at=_aware(order.completed_at),
        ))
    return rows
