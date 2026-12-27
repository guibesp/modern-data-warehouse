"""Clickstream generation: browsing sessions plus the sessions that led to orders.

Kept apart from ``World`` because events never feed back into the operational state, so the days
that are already on disk do not have to be regenerated.
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta

from source_simulator.world import BROWSING_SESSIONS_PER_DAY, DayChanges, World

MAX_DELIVERY_DELAY_DAYS = 3


def _event(session: dict, position: int, kind: str, at: datetime, **extra: object) -> dict:
    return {
        "event_id": f"{session['session_id']}-e{position}",
        "event_type": kind,
        "event_ts": at.isoformat(),
        **session,
        "product_id": None,
        "order_id": None,
        **extra,
    }


def sessions_of_day(world: World, changes: DayChanges) -> list[list[dict]]:
    """Return the sessions that started on the day, each one as an ordered list of events."""
    day = changes.day
    rng = random.Random(f"{world.seed}:{day}:clickstream")
    products = sorted(world.products)
    campaigns = [c[0] for c in world.active_campaigns(day)]
    sessions = []

    for number in range(BROWSING_SESSIONS_PER_DAY):
        session = {
            "session_id": f"s-{day:%Y%m%d}-b{number}",
            "customer_id": rng.randint(1, len(world.customers)) if rng.random() < 0.3 else None,
            "device": rng.choices(["mobile", "desktop", "tablet"], weights=[66, 30, 4])[0],
            "utm_campaign": rng.choice(campaigns) if rng.random() < 0.4 else None,
        }
        at = World._moment(day, rng)
        steps = ["page_view", *["product_view"] * rng.choices([0, 1, 2, 3], [30, 35, 20, 15])[0]]
        if steps[-1] == "product_view" and rng.random() < 0.18:
            steps.append("add_to_cart")
            if rng.random() < 0.35:
                steps.append("checkout_start")
        events = []
        for position, kind in enumerate(steps, start=1):
            product = rng.choice(products) if kind in ("product_view", "add_to_cart") else None
            events.append(_event(session, position, kind, at, product_id=product))
            at += timedelta(seconds=rng.randint(5, 240))
        sessions.append(events)

    for order in changes.orders.values():
        if order["session_id"] is None or order["placed_at"].date() != day:
            continue
        session = {
            "session_id": order["session_id"],
            "customer_id": order["customer_id"],
            "device": "mobile" if order["sales_channel"] == "app" else "desktop",
            "utm_campaign": order["_campaign"],
        }
        lines = world.items_by_order[order["order_id"]]
        steps = [("page_view", None)]
        for line in lines:
            steps += [("product_view", line["product_id"]), ("add_to_cart", line["product_id"])]
        steps += [("checkout_start", None), ("purchase", None)]
        at = order["placed_at"] - timedelta(seconds=45 * (len(steps) - 1))
        events = []
        for position, (kind, product) in enumerate(steps, start=1):
            reference = order["order_id"] if kind == "purchase" else None
            events.append(
                _event(session, position, kind, at, product_id=product, order_id=reference)
            )
            at += timedelta(seconds=45)
        sessions.append(events)
    return sessions


def deliver(sessions: list[list[dict]], day: date, seed: int) -> dict[date, list[dict]]:
    """Assign events to delivery files, adding the defects a real collector produces.

    About 2% of the sessions arrive one to three days late (devices that were offline), 0.5% of the
    events are delivered twice and 0.2% lose their timestamp.
    """
    rng = random.Random(f"{seed}:{day}:delivery")
    files: dict[date, list[dict]] = {day: []}
    for events in sessions:
        delay = rng.randint(1, MAX_DELIVERY_DELAY_DAYS) if rng.random() < 0.02 else 0
        target = files.setdefault(day + timedelta(days=delay), [])
        for event in events:
            draw = rng.random()
            target.append({**event, "event_ts": None} if draw < 0.002 else event)
            if draw > 0.995:
                target.append(event)
    return files
