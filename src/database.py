"""Database connection (SQLAlchemy)."""
import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_URL = os.environ.get("KDS_DB_URL", f"sqlite:///{DATA_DIR / 'kitchen.db'}")

engine = create_engine(DB_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False)


class Base(DeclarativeBase):
    """Parent class of all tables."""


def get_db():
    """Give a request its own database session and always close it afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create the tables if they do not exist yet."""
    DATA_DIR.mkdir(exist_ok=True)
    from src import models  # noqa: F401  (importing registers the tables)

    Base.metadata.create_all(engine)
