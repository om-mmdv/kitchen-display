"""Fake data for demos: example cooks, two weeks of finished orders, and random new orders.
Used by scripts/seed_history.py and by the Streamlit demo (streamlit_app.py)."""
import random
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from src import analytics, demo_data, service
from src.models import Cook, Dish, ItemStatusChange, Order, OrderItem, utcnow
from src.schemas import ItemIn, OrderCreate

CUSTOMERS = demo_data.NAMES
COMMENTS = [None, None, None, "No onions", "Extra sauce", "Well done", "Allergy: nuts"]


def ensure_cooks(db: Session) -> dict:
    """Make sure the three demo cooks exist. Returns {name: Cook}."""
    cooks = {}
    for name in demo_data.COOK_SPEED:
        cook = db.scalars(select(Cook).where(Cook.name == name)).first()
        if cook is None:
            cook = Cook(name=name)
            db.add(cook)
            db.flush()
        cooks[name] = cook
    db.commit()
    return cooks


def seed_history(db: Session, days: int = 14) -> int:
    """Replace the previous demo history (orders with id 'demo-...') by freshly generated finished orders."""
    for order in db.scalars(select(Order).where(Order.external_id.like("demo-%"))).all():
        db.delete(order)
    db.commit()

    cooks = ensure_cooks(db)
    dishes = {}

    def get_dish(name):
        key = service.normalize(name)
        if key not in dishes:
            dish = db.scalars(select(Dish).where(Dish.key == key)).first()
            if dish is None:
                dish = Dish(key=key, name=name)
                db.add(dish)
                db.flush()
            dishes[key] = dish
        return dishes[key]

    history = demo_data.generate(days, utcnow(), analytics.local_timezone())
    for data in history:
        order = Order(
            source=data["source"],
            external_id=data["external_id"],
            display_number="",
            customer_name=data["customer_name"],
            accepted_at=data["accepted_at"],
            pickup_at=data["pickup_at"],
            pickup_from_platform=data["pickup_from_platform"],
            completed_at=data["completed_at"],
        )
        for item in data["items"]:
            cook = cooks[item["cook"]]
            order.items.append(OrderItem(
                dish=get_dish(item["dish"]),
                name=item["dish"],
                quantity=item["quantity"],
                status="done",
                cook=cook,
                started_at=item["started_at"],
                finished_at=item["finished_at"],
                history=[
                    ItemStatusChange(from_status=None, to_status="new", changed_at=data["accepted_at"]),
                    ItemStatusChange(from_status="new", to_status="cooking", cook_id=cook.id, changed_at=item["started_at"]),
                    ItemStatusChange(from_status="cooking", to_status="done", cook_id=cook.id, changed_at=item["finished_at"]),
                ],
            ))
        db.add(order)
        db.flush()
        order.display_number = f"{data['source'][0].upper()}{order.id:04d}"
    db.commit()
    return len(history)


def simulate_order(db: Session, rng: random.Random = None) -> Order:
    """Create one random new order, as if Wolt or Bolt had just sent it."""
    rng = rng or random.Random()
    source = rng.choice(["wolt", "bolt"])
    names = rng.sample(list(demo_data.DISHES), k=rng.choice([1, 1, 2, 3]))
    data = OrderCreate(
        source=source,
        external_id=f"sim-{uuid.uuid4().hex[:10]}",
        customer_name=rng.choice(CUSTOMERS),
        pickup_at=utcnow() + timedelta(minutes=rng.randint(8, 18)) if source == "wolt" else None,
        items=[ItemIn(name=name, quantity=rng.choice([1, 1, 1, 2]), comment=rng.choice(COMMENTS)) for name in names],
    )
    order, _ = service.create_order(db, data)
    return order
