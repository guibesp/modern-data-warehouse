from collections import Counter
from datetime import date, datetime, timedelta

import pytest

from source_simulator.clickstream import deliver, sessions_of_day
from source_simulator.world import World, midnight

START = date(2026, 7, 1)


def simulate(days: int, seed: int = 7) -> tuple[World, list]:
    world = World(seed, START)
    return world, [world.advance() for _ in range(days)]


@pytest.fixture(scope="module")
def month():
    return simulate(45)


def test_replaying_the_same_seed_reproduces_every_change(month):
    _, changes = month
    _, replayed = simulate(45)
    assert replayed == changes


def test_different_seeds_produce_different_histories(month):
    _, other = simulate(45, seed=8)
    assert other != month[1]


def test_payment_amount_matches_order_total(month):
    world, _ = month
    for payment in world.payments.values():
        order = world.orders[payment["order_id"]]
        lines = world.items_by_order[payment["order_id"]]
        total = order["shipping_fee"] + sum(
            line["quantity"] * line["unit_price"] - line["discount_amount"] for line in lines
        )
        assert payment["amount_cents"] == total * 100


def test_shipped_orders_always_have_exactly_one_settled_payment(month):
    world, _ = month
    settled = Counter(
        p["order_id"] for p in world.payments.values() if p["status"] in ("CAPTURED", "REFUNDED")
    )
    shipped = [o["order_id"] for o in world.orders.values() if o["shipped_at"]]
    assert shipped
    assert all(settled[order_id] == 1 for order_id in shipped)


def test_changes_carry_timestamps_of_the_simulated_day_only(month):
    for changes in month[1][1:]:
        low, high = midnight(changes.day), midnight(changes.day + timedelta(days=1))
        for row in [*changes.orders.values(), *changes.payments.values()]:
            assert low <= row["updated_at"] < high


def test_some_payments_are_published_after_the_day_they_happened(month):
    late = [
        p
        for changes in month[1]
        for p in changes.payments.values()
        if p["visible_at"] > p["updated_at"]
    ]
    assert late


def test_ad_spend_of_the_previous_day_is_restated(month):
    restated = [
        spend_date
        for changes in month[1]
        for _, spend_date in changes.campaign_spend
        if spend_date < changes.day
    ]
    assert restated


def test_retired_products_disappear_from_the_catalogue(month):
    world, history = month
    deleted = [product_id for changes in history for product_id in changes.deleted_products]
    assert deleted
    assert not set(deleted) & set(world.products)


def test_delivery_delays_duplicates_and_corrupts_a_small_share_of_events():
    world = World(7, START)
    sessions = sessions_of_day(world, world.advance())
    files = deliver(sessions, START, seed=7)
    delivered = [event for events in files.values() for event in events]
    ids = Counter(event["event_id"] for event in delivered)

    assert set(ids) == {event["event_id"] for events in sessions for event in events}
    assert max(files) > START, "no session was delivered late"
    assert any(count > 1 for count in ids.values())
    assert 0 < sum(event["event_ts"] is None for event in delivered) < len(delivered) * 0.01


def test_events_of_a_session_are_chronological():
    world = World(7, START)
    for events in sessions_of_day(world, world.advance()):
        moments = [datetime.fromisoformat(event["event_ts"]) for event in events]
        assert moments == sorted(moments)
