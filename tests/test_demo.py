"""The demo data helpers and a smoke test of the Streamlit app."""
from pathlib import Path

from streamlit.testing.v1 import AppTest


from src import analytics, demo_seed, service
from src.models import utcnow


def test_simulated_orders_land_on_the_board(db):
    demo_seed.simulate_order(db)
    demo_seed.simulate_order(db)
    cards = service.list_cards(db)
    assert cards and all(card.status == "new" for card in cards)


def test_seed_history_is_repeatable_and_feeds_the_analytics(db):
    first = demo_seed.seed_history(db, 3)
    assert first > 0
    assert demo_seed.seed_history(db, 3) > 0           # run again: old demo orders are replaced, not doubled
    rows = service.analytics_rows(db, utcnow().replace(year=2000))
    result = analytics.compute(rows, analytics.local_timezone())
    assert result["kpi"]["orders"] > 0 and len(result["cooks"]) == 3


def test_streamlit_app_starts_without_errors():
    app_file = Path(__file__).resolve().parent.parent / "streamlit_app.py"
    app = AppTest.from_file(str(app_file), default_timeout=120).run()
    assert not app.exception
    app.sidebar.radio[0].set_value("Analytics").run()
    assert not app.exception
