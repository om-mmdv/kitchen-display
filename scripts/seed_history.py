"""Fill the database with fake history (default 14 days) so the analytics page has something to show.
Usage: python scripts/seed_history.py [days]
Safe to run again: it first removes the previous demo orders (their ids start with 'demo-'). Real orders stay."""
import sys
from datetime import timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select

from src import analytics, demo_data, service
from src.database import SessionLocal, init_db
from src.models import Cook, Dish, ItemStatusChange, Order, OrderItem, utcnow

days = int(sys.argv[1]) if len(sys.argv) > 1 else 14
init_db()

with SessionLocal() as db:
    old = db.scalars(select(Order).where(Order.external_id.like("demo-%"))).all()
    for order in old:
        db.delete(order)
    db.commit()
    print(f"removed {len(old)} old demo orders")

    cooks = {}
    for name in demo_data.COOK_SPEED:
        cook = db.scalars(select(Cook).where(Cook.name == name)).first()
        if cook is None:
            cook = Cook(name=name)
            db.add(cook)
            db.flush()
        cooks[name] = cook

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
    print(f"created {len(history)} demo orders for the last {days} days")
