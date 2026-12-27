from datetime import date, timedelta

import pytest

from mdw import warehouse
from mdw.extract import SourceNotReady, SourceUnavailable
from mdw.warehouse import QualityGateFailed
from source_simulator import incidents

from .conftest import FIRST_LOAD

NEXT_DAY = FIRST_LOAD + timedelta(days=1)
RAW_COUNTS = " UNION ALL ".join(
    f"SELECT '{name}', count(*) FROM raw.{name}"
    for name in (
        "campaign_spend", "campaigns", "clickstream", "customers", "inventory",
        "order_items", "orders", "payments", "products",
    )
)  # fmt: skip


def test_first_load_brings_every_record_of_every_source(platform):
    platform.load(FIRST_LOAD)
    loaded = dict(platform.query(RAW_COUNTS))
    for table in ("customers", "products", "orders", "order_items"):
        assert loaded[table] == platform.source(f"SELECT count(*) FROM shop.{table}")[0][0]
    published = "SELECT count(*) FROM partner.payments WHERE visible_at < %s::date + 1"
    assert loaded["payments"] == platform.source(published, FIRST_LOAD)[0][0]
    assert loaded["clickstream"] == platform.scalar(
        "SELECT count(DISTINCT payload->>'event_id') FROM raw.clickstream"
    )


def test_repeating_a_load_changes_nothing(platform):
    platform.load(FIRST_LOAD)
    before = platform.query(RAW_COUNTS)
    platform.load(FIRST_LOAD)
    assert platform.query(RAW_COUNTS) == before
    assert platform.scalar(
        "SELECT sum(rows_inserted + rows_deleted) FROM ops.load_batch WHERE batch_id > 9"
    ) == 0  # fmt: skip


def test_incremental_loads_keep_every_observed_version(platform):
    platform.load(FIRST_LOAD, "orders")
    platform.advance_sources(NEXT_DAY)
    platform.load(NEXT_DAY, "orders")

    statuses = platform.query(
        """
        SELECT array_agg(payload->>'status' ORDER BY _effective_at) FROM raw.orders
        GROUP BY _record_key HAVING count(*) > 1
        """
    )
    assert ["paid", "shipped"] in [row[0] for row in statuses]
    read, total = platform.query(
        "SELECT rows_read, (SELECT count(*) FROM raw.orders) FROM ops.load_batch "
        "ORDER BY batch_id DESC LIMIT 1"
    )[0]
    assert read < total / 2, "the second load should not read the whole table"


def test_outage_in_the_middle_of_the_pages_loads_nothing_and_recovers(platform):
    platform.load(FIRST_LOAD, "payments")
    before = platform.scalar("SELECT count(*) FROM raw.payments")
    watermark = warehouse.read_watermark(platform.settings.warehouse_dsn, "payments")

    target = FIRST_LOAD + timedelta(days=3)
    platform.advance_sources(target)
    platform.inject_fault(after=1, times=4)
    with pytest.raises(SourceUnavailable):
        platform.load(target, "payments")
    assert platform.last_batch("payments")[0] == "failed"
    assert platform.scalar("SELECT count(*) FROM raw.payments") == before
    assert warehouse.read_watermark(platform.settings.warehouse_dsn, "payments") == watermark

    platform.load(target, "payments")
    assert platform.scalar(
        "SELECT count(DISTINCT _record_key) FROM raw.payments"
    ) == platform.source(
        "SELECT count(*) FROM partner.payments WHERE visible_at < %s::date + 1", target
    )[0][0]  # fmt: skip


def test_short_outage_is_absorbed_by_retries(platform):
    platform.inject_fault(times=2)
    platform.load(FIRST_LOAD, "payments")
    assert platform.last_batch("payments") == ("succeeded", None)


def test_next_run_covers_a_day_that_was_never_loaded(platform):
    platform.load(FIRST_LOAD)
    platform.advance_sources(NEXT_DAY + timedelta(days=1))
    platform.load(NEXT_DAY + timedelta(days=1))
    missed = "payload->>%s >= %s AND payload->>%s < %s"
    limits = str(NEXT_DAY), str(NEXT_DAY + timedelta(days=1))
    for table, column in (("orders", "placed_at"), ("order_items", "updated_at")):
        parameters = (column, limits[0], column, limits[1])
        loaded = platform.scalar(
            f"SELECT count(DISTINCT _record_key) FROM raw.{table} WHERE {missed}", *parameters
        )
        expected = f"SELECT count(*) FROM shop.{table} WHERE {column} >= %s AND {column} < %s"
        assert loaded == platform.source(expected, *(f"{day} 00:00+00" for day in limits))[0][0] > 0
    files = "SELECT count(*) FROM ops.loaded_file WHERE file_name LIKE %s"
    assert platform.scalar(files, f"%{NEXT_DAY}%") == 2


def test_lookback_recovers_payments_published_after_their_window(platform):
    platform.load(FIRST_LOAD, "payments")
    late = platform.source(
        """
        SELECT payment_id FROM partner.payments
        WHERE updated_at < %(day)s::date + 1 AND visible_at >= %(day)s::date + 1
        """.replace("%(day)s", f"'{FIRST_LOAD}'")
    )
    keys = [row[0] for row in late]
    assert keys, "the scenario needs a payment published late"
    query = "SELECT count(DISTINCT _record_key) FROM raw.payments WHERE _record_key = ANY(%s)"
    assert platform.scalar(query, keys) == 0

    platform.advance_sources(NEXT_DAY)
    platform.load(NEXT_DAY, "payments")
    assert platform.scalar(query, keys) == len(keys)


def test_missing_file_blocks_only_its_dataset_until_it_arrives(platform):
    landing = platform.settings.landing_dir
    platform.load(FIRST_LOAD)
    platform.advance_sources(NEXT_DAY)
    incidents.hold_inventory(landing, NEXT_DAY)
    with pytest.raises(SourceNotReady):
        platform.load(NEXT_DAY)
    failed = platform.query("SELECT dataset FROM ops.load_batch WHERE status = 'failed'")
    assert failed == [("inventory",)]

    incidents.release_inventory(landing, NEXT_DAY)
    platform.load(NEXT_DAY, "inventory")
    assert platform.last_batch("inventory")[0] == "succeeded"


def test_corrupted_file_is_rejected_and_replaced_by_its_correction(platform):
    landing = platform.settings.landing_dir
    incidents.corrupt_inventory(landing, FIRST_LOAD)
    with pytest.raises(QualityGateFailed):
        platform.load(FIRST_LOAD, "inventory")
    assert platform.scalar("SELECT count(*) FROM raw.inventory") == 0
    reasons = platform.query("SELECT DISTINCT unnest(reasons) FROM ops.rejected_record")
    assert reasons == [("on_hand_qty: not a valid integer",)]

    incidents.correct_inventory(landing, FIRST_LOAD)
    platform.load(FIRST_LOAD, "inventory")
    snapshot = "FROM raw.inventory WHERE payload->>'snapshot_date' = %s"
    assert platform.query(
        f"SELECT count(*), count(DISTINCT _reference LIKE '%%_r2.csv%%') {snapshot}",
        str(FIRST_LOAD),
    ) == [(platform.source("SELECT count(*) * 2 FROM shop.products")[0][0], 1)]


def test_tolerated_rejections_are_quarantined_with_their_reason(platform):
    platform.load(FIRST_LOAD, "clickstream")
    reasons = platform.query("SELECT DISTINCT unnest(reasons) FROM ops.rejected_record")
    assert reasons == [("event_ts: missing",)]
    rejected = platform.scalar("SELECT rows_rejected FROM ops.load_batch")
    assert 0 < rejected <= platform.scalar("SELECT rows_read FROM ops.load_batch") * 0.01


def test_deleted_product_becomes_a_tombstone_and_can_come_back(platform):
    platform.load(FIRST_LOAD, "products")
    product = platform.source("DELETE FROM shop.products WHERE product_id = 5 RETURNING *")[0]
    platform.load(NEXT_DAY, "products")
    history = "SELECT _is_deleted FROM raw.products WHERE _record_key = '5' ORDER BY _effective_at"
    assert platform.query(history) == [(False,), (True,)]

    platform.source("INSERT INTO shop.products VALUES (%s, %s, %s, %s, %s, %s)", *product)
    platform.load(NEXT_DAY + timedelta(days=1), "products")
    assert platform.query(history) == [(False,), (True,), (False,)]


@pytest.mark.parametrize("survivors", [0, 40])
def test_truncated_catalogue_does_not_delete_the_warehouse_copy(platform, survivors):
    platform.load(FIRST_LOAD, "products")
    platform.source("DELETE FROM shop.products WHERE product_id > %s", survivors)
    with pytest.raises(QualityGateFailed):
        platform.load(NEXT_DAY, "products")
    assert platform.scalar("SELECT count(*) FROM raw.products WHERE _is_deleted") == 0


def test_snapshot_of_an_old_day_is_skipped(platform):
    platform.load(FIRST_LOAD, "products")
    platform.source("UPDATE shop.products SET list_price = 1 WHERE product_id = 1")
    platform.load(FIRST_LOAD - timedelta(days=3), "products")
    assert platform.last_batch("products")[0] == "skipped"
    assert platform.scalar("SELECT count(*) FROM raw.products WHERE _record_key = '1'") == 1


def test_crash_before_commit_leaves_no_trace_in_the_data(platform, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(warehouse, "advance_watermark", _crash)
        with pytest.raises(KeyboardInterrupt):
            platform.load(FIRST_LOAD, "orders")
    assert platform.scalar("SELECT count(*) FROM raw.orders") == 0
    assert platform.last_batch("orders")[0] == "running"

    platform.load(FIRST_LOAD, "orders")
    statuses = platform.query("SELECT status FROM ops.load_batch ORDER BY batch_id")
    assert statuses == [("abandoned",), ("succeeded",)]


def _crash(*_):
    raise KeyboardInterrupt


def test_new_source_column_is_loaded_and_reported(platform):
    platform.source("ALTER TABLE shop.orders ADD COLUMN gift_wrap boolean DEFAULT false")
    platform.load(FIRST_LOAD, "orders")
    assert platform.scalar("SELECT unknown_fields FROM ops.load_batch") == ["gift_wrap"]
    assert platform.scalar("SELECT count(*) FROM raw.orders WHERE payload ? 'gift_wrap'") > 0


def test_removed_required_column_fails_the_batch(platform):
    platform.source("ALTER TABLE shop.orders DROP COLUMN sales_channel")
    with pytest.raises(QualityGateFailed, match="sales_channel: missing"):
        platform.load(FIRST_LOAD, "orders")


def test_reprocessing_an_old_day_does_not_move_the_watermark_back(platform):
    platform.load(FIRST_LOAD, "orders")
    platform.load(date(2026, 7, 5), "orders")
    watermark = warehouse.read_watermark(platform.settings.warehouse_dsn, "orders")
    assert watermark.date() == NEXT_DAY
