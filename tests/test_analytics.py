from datetime import datetime, timedelta, timezone

from src.analytics import Row, compute

UTC = timezone.utc
T0 = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def row(order_id, dish="Burger", cook="Anar", wait=60, cooking=300, quantity=1, pickup_in=900, done=True):
    started = T0 + timedelta(seconds=wait)
    finished = started + timedelta(seconds=cooking)
    return Row(order_id, dish, quantity, cook, T0, started, finished, T0 + timedelta(seconds=pickup_in),
               finished if done else None)


def test_empty_input_does_not_crash():
    result = compute([], UTC)
    assert result["kpi"]["orders"] == 0
    assert result["popular_dishes"] == [] and result["cooks"] == []
    assert result["kpi"]["on_time_rate"] is None


def test_popularity_counts_portions_not_cards():
    result = compute([row("1", quantity=3), row("2", dish="Fries")], UTC)
    assert result["popular_dishes"][0] == {"dish": "Burger", "quantity": 3, "share": 75.0}


def test_medians_ignore_one_extreme_value():
    rows = [row(str(i), cooking=300) for i in range(4)] + [row("x", cooking=6000)]
    assert compute(rows, UTC)["kpi"]["median_cook_seconds"] == 300


def test_impossible_times_are_excluded():
    rows = [row("1"), row("2", cooking=3 * 3600)]
    result = compute(rows, UTC)
    assert result["excluded"] == 1
    assert result["kpi"]["median_cook_seconds"] == 300


def test_cook_speed_is_relative_to_the_same_dish():
    rows = []
    for i in range(6):
        rows.append(row(f"a{i}", cook="Fast", cooking=240))
        rows.append(row(f"b{i}", cook="Slow", cooking=360))
    by_name = {c["cook"]: c for c in compute(rows, UTC)["cooks"]}
    assert by_name["Fast"]["relative_speed"] < 1 < by_name["Slow"]["relative_speed"]


def test_too_few_samples_gives_no_speed_verdict():
    rows = [row(str(i)) for i in range(3)]
    assert compute(rows, UTC)["cooks"][0]["relative_speed"] is None


def test_on_time_rate_counts_orders_ready_before_pickup():
    rows = [row("early", pickup_in=900), row("late", pickup_in=100)]   # takes 360 s in total
    assert compute(rows, UTC)["kpi"]["on_time_rate"] == 50.0


def test_hour_buckets_use_the_given_timezone():
    baku = timezone(timedelta(hours=4))
    result = compute([row("1")], baku)
    assert result["by_hour"][16]["dishes"] == 1      # 12:00 UTC = 16:00 in Baku
