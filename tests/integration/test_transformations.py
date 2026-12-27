import json
from dataclasses import replace
from datetime import timedelta

import pytest

from mdw import transform
from mdw.export import export_package
from mdw.reconcile import ReconciliationFailed, reconcile
from mdw.transform import TransformationFailed

from .conftest import FIRST_LOAD

MODELS = [
    "staging.stg_web__events", "core.dim_customer", "core.dim_product", "core.dim_campaign",
    "core.fct_sessions", "core.fct_orders", "core.fct_order_items", "core.fct_payments",
    "core.fct_inventory_daily", "core.fct_campaign_daily", "marts.mart_sales_daily",
    "marts.mart_product_monthly", "marts.mart_customer_value", "marts.mart_customer_retention",
    "marts.mart_campaign_monthly", "marts.mart_web_funnel_daily",
]  # fmt: skip


def fingerprints(platform) -> dict[str, str]:
    """Order-independent digest of the content of every model."""
    return {
        model: platform.scalar(
            f"SELECT md5(string_agg(line, '' ORDER BY line)) "
            f"FROM (SELECT m::text AS line FROM {model} m) t"
        )
        for model in MODELS
    }


def test_daily_increments_and_full_rebuild_produce_the_same_warehouse(platform):
    platform.load(FIRST_LOAD)
    transform.dbt(platform.settings, "run")
    for offset in (1, 2):
        day = FIRST_LOAD + timedelta(days=offset)
        platform.advance_sources(day)
        platform.load(day)
        transform.dbt(platform.settings, "run")
    incremental = fingerprints(platform)

    versions = platform.scalar("SELECT count(*) FROM core.dim_customer WHERE version_number > 1")
    assert versions > 0, "the scenario needs customer changes"

    transform.dbt(platform.settings, "run", "--full-refresh")
    rebuilt = fingerprints(platform)
    assert [m for m in MODELS if incremental[m] != rebuilt[m]] == []


def test_sale_keeps_the_attributes_valid_at_purchase_time(platform):
    platform.load(FIRST_LOAD)
    order, customer, city, product, cost = platform.source(
        """
        SELECT o.order_id, o.customer_id, c.city, i.product_id, p.unit_cost
        FROM shop.orders o JOIN shop.customers c USING (customer_id)
        JOIN shop.order_items i USING (order_id) JOIN shop.products p USING (product_id)
        ORDER BY o.placed_at DESC LIMIT 1
        """
    )[0]
    next_day = FIRST_LOAD + timedelta(days=1)
    platform.source(
        "UPDATE shop.customers SET city = 'Moved', updated_at = %s WHERE customer_id = %s",
        f"{next_day} 10:00+00", customer,
    )  # fmt: skip
    platform.source(
        "UPDATE shop.products SET unit_cost = unit_cost + 100 WHERE product_id = %s", product
    )
    for name in ("inventory", "clickstream"):
        platform.contracts[name] = _without_daily_files(platform.contracts[name])
    platform.load(next_day)
    transform.build_all(platform.settings)

    assert platform.query(
        """
        SELECT c.city, p.unit_cost FROM core.fct_order_items i
        JOIN core.dim_customer c USING (customer_key) JOIN core.dim_product p USING (product_key)
        WHERE i.order_id = %s AND p.product_id = %s
        """,
        order, product,
    ) == [(city, cost)]  # fmt: skip
    current = "SELECT city FROM core.dim_customer WHERE is_current AND customer_id = %s"
    assert platform.scalar(current, customer) == "Moved"


def _without_daily_files(contract):
    return replace(contract, require_daily=False)


def test_source_that_moved_past_the_interval_still_loads_consistently(platform):
    """Regression: orders updated after the interval were skipped while their lines were loaded."""
    platform.advance_sources(FIRST_LOAD + timedelta(days=2))
    platform.load(FIRST_LOAD)
    end = f"{FIRST_LOAD + timedelta(days=1)} 00:00+00"
    changed_later = "SELECT count(*) FROM shop.orders WHERE placed_at < %s AND updated_at >= %s"
    assert platform.source(changed_later, end, end)[0][0] > 0

    reconcile(platform.settings, platform.contracts.values(), "source ahead")
    transform.build_all(platform.settings)


def test_transformations_wait_until_every_source_reaches_the_same_day(platform):
    platform.load(FIRST_LOAD)
    platform.advance_sources(FIRST_LOAD + timedelta(days=1))
    platform.load(FIRST_LOAD + timedelta(days=1), "orders")
    with pytest.raises(TransformationFailed):
        transform.check_sources(platform.settings)


def test_reconciliation_finds_rows_the_incremental_load_cannot_see(platform):
    platform.load(FIRST_LOAD)
    contracts = platform.contracts.values()
    reconcile(platform.settings, contracts, "clean")

    # A physical delete and an update that leaves updated_at untouched.
    platform.source(
        "DELETE FROM shop.order_items WHERE order_item_id = (SELECT min(order_item_id) "
        "FROM shop.order_items WHERE discount_amount = 0 AND quantity = 1)"
    )
    platform.source(
        "UPDATE shop.orders SET shipping_fee = shipping_fee + 5 "
        "WHERE order_id = (SELECT min(order_id) FROM shop.orders)"
    )
    with pytest.raises(ReconciliationFailed) as failure:
        reconcile(platform.settings, contracts, "dirty")
    assert "order_items.records" in str(failure.value)
    assert "orders.shipping_fee" in str(failure.value)
    assert "customers" not in str(failure.value)


def test_export_is_valid_and_survives_a_failed_attempt(platform, monkeypatch):
    platform.load(FIRST_LOAD)
    transform.build_all(platform.settings)
    package = export_package(platform.settings)
    metadata = json.loads((package / "case-study.json").read_text(encoding="utf-8"))
    metrics = {metric["name"]: metric["value"] for metric in metadata["metrics"]}
    assert metrics["Order lines modelled"] == platform.scalar(
        "SELECT count(*) FROM raw.order_items"
    )
    sales = json.loads((package / "data/sales_daily.json").read_text(encoding="utf-8"))
    assert sum(row["orders_placed"] for row in sales) == platform.scalar(
        "SELECT count(*) FROM raw.orders"
    ) - platform.scalar(
        "SELECT count(*) - count(DISTINCT _record_key) FROM raw.orders"
    )  # fmt: skip

    monkeypatch.setattr("mdw.export.validate_package", _refuse)
    with pytest.raises(ValueError, match="refused"):
        export_package(platform.settings)
    assert json.loads((package / "case-study.json").read_text(encoding="utf-8")) == metadata


def _refuse(*_):
    raise ValueError("refused")
