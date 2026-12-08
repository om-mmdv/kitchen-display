"""Analytics: popular dishes, how fast cooks start and cook, load by hour.
Pure functions: they get plain rows and know nothing about the database."""
import os
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone, tzinfo
from statistics import median
from typing import Dict, List, Optional, Tuple

# A card forgotten for hours is a data error, not a speed. Such cards are left out and counted as 'excluded'.
MAX_WAIT_SECONDS = 3 * 3600
MAX_COOK_SECONDS = 2 * 3600
# Cooks are compared only on dishes that were cooked at least this many times.
MIN_SAMPLES = 5


@dataclass
class Row:
    """One dish card with its order data."""

    order_id: int
    dish: str
    quantity: int
    cook: Optional[str]
    accepted_at: datetime
    started_at: Optional[datetime]
    finished_at: Optional[datetime]
    pickup_at: datetime
    order_completed_at: Optional[datetime]


def local_timezone() -> tzinfo:
    """The kitchen's time zone, used to group orders by hour of the day."""
    name = os.environ.get("KDS_TIMEZONE", "Asia/Baku")
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name)
    except Exception:
        # No time zone database (common on Windows: run 'pip install tzdata'). Baku has no daylight saving: UTC+4.
        return timezone(timedelta(hours=4))


def _seconds(start: datetime, end: datetime) -> float:
    return (end - start).total_seconds()


def _median(values: List[float]) -> Optional[int]:
    return round(median(values)) if values else None


def compute(rows: List[Row], tz: tzinfo) -> dict:
    # ---- demand: what people order (all cards, finished or not) ----
    popular: Counter = Counter()
    for row in rows:
        popular[row.dish] += row.quantity
    total_units = sum(popular.values())
    popular_dishes = [
        {"dish": dish, "quantity": quantity, "share": round(100 * quantity / total_units, 1)}
        for dish, quantity in popular.most_common(10)
    ]

    # ---- speed: only cards that were started and finished ----
    finished: List[Tuple[Row, float, float]] = []      # (row, seconds waited to start, seconds spent cooking)
    excluded = 0
    for row in rows:
        if row.started_at and row.finished_at:
            wait = _seconds(row.accepted_at, row.started_at)
            cook = _seconds(row.started_at, row.finished_at)
            if wait < 0 or cook < 0 or wait > MAX_WAIT_SECONDS or cook > MAX_COOK_SECONDS:
                excluded += 1
                continue
            finished.append((row, wait, cook))

    # A fair comparison of cooks: compare each card with the kitchen's median time for the SAME dish and quantity.
    samples: Dict[Tuple[str, int], List[float]] = defaultdict(list)
    for row, _, cook in finished:
        samples[(row.dish, row.quantity)].append(cook)
    reference = {key: median(values) for key, values in samples.items() if len(values) >= MIN_SAMPLES}

    per_cook: Dict[str, dict] = defaultdict(lambda: {"waits": [], "cooks": [], "units": 0, "ratios": []})
    for row, wait, cook in finished:
        if not row.cook:
            continue
        stats = per_cook[row.cook]
        stats["waits"].append(wait)
        stats["cooks"].append(cook)
        stats["units"] += row.quantity
        base = reference.get((row.dish, row.quantity))
        if base:
            stats["ratios"].append(cook / base)

    cooks = []
    for name, stats in per_cook.items():
        ratio = median(stats["ratios"]) if len(stats["ratios"]) >= MIN_SAMPLES else None
        cooks.append({
            "cook": name,
            "dishes": len(stats["cooks"]),
            "units": stats["units"],
            "median_wait_seconds": _median(stats["waits"]),
            "median_cook_seconds": _median(stats["cooks"]),
            "relative_speed": round(ratio, 2) if ratio is not None else None,   # 0.85 = 15% faster than average
        })
    cooks.sort(key=lambda item: -item["dishes"])

    # ---- load and waiting by hour of the day (local time) ----
    hours = [{"hour": hour, "dishes": 0, "waits": []} for hour in range(24)]
    for row in rows:
        hours[row.accepted_at.astimezone(tz).hour]["dishes"] += 1
    for row, wait, _ in finished:
        hours[row.accepted_at.astimezone(tz).hour]["waits"].append(wait)
    by_hour = [
        {"hour": item["hour"], "dishes": item["dishes"], "median_wait_seconds": _median(item["waits"])}
        for item in hours
    ]

    # ---- was the order ready before the courier came? ----
    completed = {row.order_id: (row.order_completed_at, row.pickup_at) for row in rows if row.order_completed_at}
    on_time = sum(1 for done_at, pickup_at in completed.values() if done_at <= pickup_at)

    return {
        "kpi": {
            "orders": len({row.order_id for row in rows}),
            "dishes": len(rows),
            "units": total_units,
            "median_wait_seconds": _median([wait for _, wait, _ in finished]),
            "median_cook_seconds": _median([cook for _, _, cook in finished]),
            "orders_completed": len(completed),
            "on_time_rate": round(100 * on_time / len(completed), 1) if completed else None,
        },
        "popular_dishes": popular_dishes,
        "cooks": cooks,
        "by_hour": by_hour,
        "excluded": excluded,
    }
