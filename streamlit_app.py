"""Public demo of the kitchen display, built with Streamlit.

Same database, same business logic (src/service.py, src/analytics.py) as the FastAPI app, only another front end.
Streamlit cannot receive Wolt/Bolt webhooks, so here new orders come from the "Simulate order" button.
Everybody who opens the demo sees the same kitchen. Run:  streamlit run streamlit_app.py
"""
import os
import random
import tempfile
from datetime import timedelta
from pathlib import Path

# The database must be chosen BEFORE src.database is imported (the engine is created at import time).
os.environ.setdefault("KDS_DB_URL", f"sqlite:///{Path(tempfile.gettempdir()) / 'kds_demo.db'}")

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from src import analytics, demo_seed, service, statuses  # noqa: E402
from src.database import SessionLocal, init_db  # noqa: E402
from src.models import utcnow  # noqa: E402

st.set_page_config(page_title="Kitchen Display demo", page_icon="🍳", layout="wide")
MAX_OPEN_CARDS = 30          # the public demo refuses new orders when the board is this full


@st.cache_resource
def setup() -> bool:
    """Runs once per server start: create tables, cooks, two weeks of history and a few live orders."""
    init_db()
    with SessionLocal() as db:
        demo_seed.seed_history(db, 14)
        rng = random.Random(1)
        for _ in range(4):
            demo_seed.simulate_order(db, rng)
    return True


def clock(seconds: float) -> str:
    seconds = int(abs(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def minutes(seconds) -> str:
    return "-" if seconds is None else f"{seconds / 60:.1f} min"


# ---------- actions (run as button callbacks, before the page redraws) ----------

def move(item_id: int, target: str, cook_id=None) -> None:
    with SessionLocal() as db:
        try:
            service.move_item(db, item_id, target, cook_id)
        except (service.ItemNotFound, statuses.TransitionError) as error:
            st.toast(f"Could not move the card: {error}")


def simulate() -> None:
    with SessionLocal() as db:
        if len([c for c in service.list_cards(db) if c.status != statuses.DONE]) >= MAX_OPEN_CARDS:
            st.toast("The board is full, finish some dishes first.")
            return
        demo_seed.simulate_order(db)


def reset_demo() -> None:
    with SessionLocal() as db:
        demo_seed.seed_history(db, 14)
    st.toast("Demo history regenerated.")


# ---------- the kitchen board ----------

def card_view(item, cooks) -> None:
    order = item.order
    pickup = service._aware(order.pickup_at)
    now = utcnow().astimezone(pickup.tzinfo)
    with st.container(border=True):
        st.caption(f"**{order.source.upper()}** · {order.display_number} · {order.customer_name or 'customer'}")
        st.markdown(f"#### {item.quantity} × {item.name}")
        if item.comment:
            st.warning(f"Note: {item.comment}", icon="📝")

        if item.status == statuses.DONE:
            cook = item.cook.name if item.cook else "-"
            waited = (service._aware(item.started_at) - service._aware(order.accepted_at)).total_seconds()
            cooked = (service._aware(item.finished_at) - service._aware(item.started_at)).total_seconds()
            st.write(f"Cook: {cook}")
            st.caption(f"Waited {clock(waited)} · cooked in {clock(cooked)}")
            slack = (pickup - service._aware(item.finished_at)).total_seconds()
            st.markdown(f":green[Ready {clock(slack)} before pickup]" if slack >= 0 else f":red[Late by {clock(slack)}]")
            return

        left = (pickup - now).total_seconds()
        estimate = " (estimate)" if not order.pickup_from_platform else ""
        if left < 0:
            st.markdown(f":red[**Overdue by {clock(left)}**]{estimate}")
        elif left <= 300:
            st.markdown(f":orange[**Courier in {clock(left)}**]{estimate}")
        else:
            st.markdown(f"**Courier in {clock(left)}**{estimate}")

        if item.status == statuses.NEW:
            st.caption(f"Waiting {clock((now - service._aware(order.accepted_at)).total_seconds())}")
            with st.popover("Start cooking", use_container_width=True):
                st.write("Who cooks it?")
                for cook in cooks:
                    st.button(cook.name, key=f"s{item.id}_{cook.id}", use_container_width=True,
                              on_click=move, args=(item.id, statuses.COOKING, cook.id))
        else:
            st.write(f"Cook: {item.cook.name}")
            st.caption(f"Cooking {clock((now - service._aware(item.started_at)).total_seconds())}")
            left_col, right_col = st.columns([3, 1])
            left_col.button("Done", key=f"d{item.id}", type="primary", use_container_width=True,
                            on_click=move, args=(item.id, statuses.DONE))
            right_col.button("Undo", key=f"u{item.id}", on_click=move, args=(item.id, statuses.NEW))


@st.fragment(run_every=3)          # redraws only the board every 3 seconds: our stand-in for the WebSocket
def kitchen_board() -> None:
    with SessionLocal() as db:
        cards = service.list_cards(db)
        cooks = service.list_cooks(db)
        columns = st.columns(3)
        for column, (status, title) in zip(columns, [(statuses.NEW, "Accepted"), (statuses.COOKING, "Cooking"), (statuses.DONE, "Done")]):
            items = [c for c in cards if c.status == status]
            if status == statuses.DONE:
                items = items[:8]
            with column:
                st.subheader(f"{title} ({len(items)})")
                for item in items:
                    card_view(item, cooks)
                if not items:
                    st.caption("Nothing here")


def kitchen_page() -> None:
    st.title("🍳 Kitchen")
    st.caption("Press **Simulate order** (left) as if Wolt or Bolt had just sent one, then start and finish its dishes. "
               "Everyone who opens this demo shares the same kitchen.")
    kitchen_board()


# ---------- analytics ----------

def analytics_page() -> None:
    st.title("📊 Analytics")
    label = st.radio("Period", ["24 hours", "7 days", "30 days"], index=1, horizontal=True)
    days = {"24 hours": 1, "7 days": 7, "30 days": 30}[label]
    with SessionLocal() as db:
        data = analytics.compute(service.analytics_rows(db, utcnow() - timedelta(days=days)), analytics.local_timezone())
    kpi = data["kpi"]
    if kpi["orders"] == 0:
        st.info("No orders in this period.")
        return

    cols = st.columns(5)
    cols[0].metric("Orders", kpi["orders"], f"{kpi['units']} portions", delta_color="off")
    cols[1].metric("Dishes", kpi["dishes"])
    cols[2].metric("Wait before start", minutes(kpi["median_wait_seconds"]), "median", delta_color="off")
    cols[3].metric("Cooking time", minutes(kpi["median_cook_seconds"]), "median", delta_color="off")
    cols[4].metric("Ready before courier", "-" if kpi["on_time_rate"] is None else f"{kpi['on_time_rate']}%")

    left, right = st.columns(2)
    with left:
        st.subheader("Popular dishes")
        popular = pd.DataFrame(data["popular_dishes"]).set_index("dish")[["quantity"]]
        st.bar_chart(popular, horizontal=True)
    with right:
        st.subheader("Cooks")
        rows = []
        for cook in data["cooks"]:
            speed = cook["relative_speed"]
            if speed is None:
                verdict = "not enough data"
            elif abs(speed - 1) < 0.03:
                verdict = "average"
            else:
                verdict = f"{abs(round((speed - 1) * 100))}% {'faster' if speed < 1 else 'slower'}"
            rows.append({"Cook": cook["cook"], "Dishes": cook["dishes"], "Wait before start": minutes(cook["median_wait_seconds"]),
                         "Cooking time": minutes(cook["median_cook_seconds"]), "Speed": verdict})
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        st.caption("Cooks are compared on the same dish and portion count, using medians.")

    hours = [h for h in data["by_hour"] if h["dishes"] > 0]
    frame = pd.DataFrame({
        "Hour": [f"{h['hour']:02d}" for h in hours],
        "Dishes": [h["dishes"] for h in hours],
        "Median wait (min)": [round((h["median_wait_seconds"] or 0) / 60, 1) for h in hours],
    }).set_index("Hour")
    a, b = st.columns(2)
    a.subheader("Load by hour")
    a.bar_chart(frame[["Dishes"]])
    b.subheader("Wait before cooking starts (min)")
    b.bar_chart(frame[["Median wait (min)"]], color="#f5a524")
    if data["excluded"]:
        st.caption(f"{data['excluded']} card(s) excluded because their times look wrong.")


# ---------- page frame ----------

setup()
with st.sidebar:
    st.header("Kitchen Display")
    page = st.radio("Page", ["Kitchen", "Analytics"], label_visibility="collapsed")
    st.button("➕ Simulate order", on_click=simulate, type="primary", use_container_width=True)
    st.button("Reset demo history", on_click=reset_demo, use_container_width=True)
    st.caption("Demo of a kitchen display for Wolt / Bolt orders. The full FastAPI + WebSocket version with signed "
               "webhooks is in the GitHub repository.")

kitchen_page() if page == "Kitchen" else analytics_page()
