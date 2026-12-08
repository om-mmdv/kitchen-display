"""Fill the database with fake history (default 14 days) so the analytics page has something to show.
Usage: python scripts/seed_history.py [days]
Safe to run again: it first removes the previous demo orders (their ids start with 'demo-'). Real orders stay."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import demo_seed
from src.database import SessionLocal, init_db

days = int(sys.argv[1]) if len(sys.argv) > 1 else 14
init_db()
with SessionLocal() as db:
    count = demo_seed.seed_history(db, days)
print(f"created {count} demo orders for the last {days} days")
