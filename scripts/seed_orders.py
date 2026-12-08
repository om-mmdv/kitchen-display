"""Add two example orders (safe to run many times)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import service
from src.database import SessionLocal, init_db
from src.schemas import ItemIn, OrderCreate

init_db()

samples = [
    OrderCreate(source="wolt", external_id="wolt-demo-1", customer_name="Aysel",
                items=[ItemIn(name="Chicken burger", quantity=2, comment="no onion"),
                       ItemIn(name="French fries")]),
    OrderCreate(source="bolt", external_id="bolt-demo-1", customer_name="Rauf",
                note="Ring the bell",
                items=[ItemIn(name="Margherita pizza", quantity=1)]),
]

with SessionLocal() as db:
    for sample in samples:
        order, created = service.create_order(db, sample)
        print(order.display_number, "created" if created else "already exists", f"({len(order.items)} dishes)")
