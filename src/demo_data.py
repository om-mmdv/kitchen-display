"""Realistic fake history for demos: lunch and dinner peaks, popular dishes, cooks who work at different speeds."""
import random
from datetime import datetime, timedelta, timezone, tzinfo
from typing import List, Optional

# dish: (popularity, typical cooking time in minutes)
DISHES = {
    "Chicken burger": (10, 7), "Cheeseburger": (8, 7), "French fries": (9, 4), "Margherita pizza": (7, 11),
    "Pepperoni pizza": (7, 12), "Caesar salad": (4, 5), "Chicken wings": (5, 9), "Pasta carbonara": (4, 10),
    "Lahmacun": (3, 8), "Chicken kebab": (5, 10),
}
COOK_SPEED = {"Anar": 0.85, "Leyla": 1.0, "Murad": 1.2}      # below 1 = faster than average
ORDERS_PER_HOUR = {11: 2, 12: 4, 13: 8, 14: 6, 15: 2, 16: 2, 17: 3, 18: 6, 19: 10, 20: 9, 21: 5, 22: 2}
NAMES = ["Aysel", "Rauf", "Nigar", "Elvin", "Leyla", "Tural", "Sevinc", "Kamran", "Gunel", "Orxan"]


def generate(days: int, now: datetime, tz: tzinfo, seed: Optional[int] = 42) -> List[dict]:
    """Orders of the last `days` days (local calendar days), all of them already finished before `now`."""
    rng = random.Random(seed)
    names, weights = list(DISHES), [DISHES[name][0] for name in DISHES]
    today = now.astimezone(tz).date()
    orders: List[dict] = []
    for back in range(days, -1, -1):
        day = today - timedelta(days=back)
        for hour, volume in ORDERS_PER_HOUR.items():
            for _ in range(max(0, round(volume * rng.uniform(0.6, 1.4)))):
                local = datetime(day.year, day.month, day.day, hour, rng.randint(0, 59), rng.randint(0, 59), tzinfo=tz)
                accepted = local.astimezone(timezone.utc)
                busy = volume / 10                                    # the busier the hour, the longer the queue
                source = rng.choice(["wolt", "bolt"])
                items, last_finish = [], accepted
                for dish in rng.choices(names, weights, k=1 + rng.choice([0, 0, 1, 2])):
                    quantity = rng.choices([1, 2, 3], [70, 25, 5])[0]
                    cook = rng.choice(list(COOK_SPEED))
                    started = accepted + timedelta(seconds=rng.uniform(30, 120 + busy * 420))
                    seconds = DISHES[dish][1] * 60 * COOK_SPEED[cook] * rng.lognormvariate(0, 0.2) * (1 + 0.3 * (quantity - 1))
                    if rng.random() < 0.01:
                        seconds *= 8                                  # a card somebody forgot to close
                    finished = started + timedelta(seconds=seconds)
                    last_finish = max(last_finish, finished)
                    items.append({"dish": dish, "quantity": quantity, "cook": cook, "started_at": started, "finished_at": finished})
                if last_finish > now:
                    continue                                          # still "in progress": leave it out of the history
                from_platform = source == "wolt"
                orders.append({
                    "source": source,
                    "external_id": f"demo-{len(orders) + 1}",
                    "customer_name": rng.choice(NAMES),
                    "accepted_at": accepted,
                    "pickup_at": accepted + timedelta(minutes=rng.randint(12, 24) if from_platform else 15),
                    "pickup_from_platform": from_platform,
                    "completed_at": last_finish,
                    "items": items,
                })
    return orders
