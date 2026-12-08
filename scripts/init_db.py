"""Create the database and add a few example cooks (only if there are none)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import inspect, select

from src.database import SessionLocal, engine, init_db
from src.models import Cook

init_db()

with SessionLocal() as db:
    if not db.scalars(select(Cook)).first():
        db.add_all([Cook(name="Anar"), Cook(name="Leyla"), Cook(name="Murad")])
        db.commit()
    print("Tables:", inspect(engine).get_table_names())
    print("Cooks:", [cook.name for cook in db.scalars(select(Cook))])
