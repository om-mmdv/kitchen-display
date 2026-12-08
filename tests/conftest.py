"""Shared test setup. Every test gets a clean temporary database and fake secrets."""
import os
import tempfile
from pathlib import Path

# This must happen BEFORE src.database is imported: the engine is created at import time.
_DB_FILE = Path(tempfile.mkdtemp()) / "test.db"
os.environ["KDS_DB_URL"] = f"sqlite:///{_DB_FILE}"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from src.database import Base, SessionLocal, engine  # noqa: E402
from src.main import app  # noqa: E402
from src.models import Cook  # noqa: E402

WOLT_SECRET = "test-wolt-secret"
BOLT_SECRET = "test-bolt-secret"


@pytest.fixture(autouse=True)
def fake_settings(monkeypatch):
    monkeypatch.setenv("WOLT_CLIENT_SECRET", WOLT_SECRET)
    monkeypatch.setenv("BOLT_WEBHOOK_SECRET", BOLT_SECRET)
    monkeypatch.setenv("WOLT_API_BASE_URL", "http://wolt.invalid")
    monkeypatch.setenv("WOLT_API_TOKEN", "token")


@pytest.fixture(autouse=True)
def clean_database():
    from src import models  # noqa: F401  (registers the tables)

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def cook(db):
    person = Cook(name="Anar")
    db.add(person)
    db.commit()
    return person


@pytest.fixture
def client():
    # No "with": we do not want the startup code to touch the real database.
    return TestClient(app)
