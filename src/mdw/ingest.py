"""Loads one dataset for one window.

A batch is a single transaction: rows, rejected records, file manifest, watermark and audit entry
become visible together or not at all. A failed batch can therefore simply be executed again.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta

import httpx
import psycopg

from mdw import warehouse
from mdw.config import Settings
from mdw.contracts import Contract
from mdw.extract import SourceRecord, Window, files, postgres
from mdw.extract.rest import PartnerApi
from mdw.warehouse import BatchCounts, QualityGateFailed, RawVersion, Rejection

logger = logging.getLogger(__name__)

# First day with file deliveries; database and API history is read without a lower limit.
HISTORY_START = date(2026, 7, 1)
MAX_PARALLEL_LOADS = 3
BEGINNING = datetime(2000, 1, 1, tzinfo=UTC)


def plan_window(contract: Contract, watermark: datetime | None, interval: Window) -> Window:
    """Extend the scheduled interval backwards to cover gaps and late updates.

    Re-running an old interval reads that interval again; it never moves the watermark back.
    """
    if watermark is None:
        return Window(BEGINNING, interval.end)
    start = min(watermark, interval.start) - contract.lookback
    return Window(min(start, interval.end - timedelta(days=1)), interval.end)


def _split_records(
    contract: Contract,
    records: Iterator[SourceRecord],
    snapshot_at: datetime,
    counts: BatchCounts,
    rejections: list[Rejection],
) -> Iterator[RawVersion]:
    for record in records:
        counts.read += 1
        if record.parse_error:
            clean, errors = dict(record.payload), [record.parse_error]
        else:
            clean, errors = contract.validate(record.payload)
            counts.unknown_fields |= contract.unknown_fields(record.payload)
        if errors:
            counts.rejected += 1
            # Rejected values were not converted, so they may not be JSON types.
            payload = {k: v if _is_json(v) else str(v) for k, v in clean.items()}
            rejections.append(Rejection(record.reference, errors, payload))
            continue
        yield RawVersion(
            key=contract.record_key(clean),
            effective_at=contract.effective_at(clean, snapshot_at),
            payload=_with_json_values(clean),
            reference=record.reference,
        )


def _is_json(value: object) -> bool:
    return value is None or isinstance(value, str | int | float | bool)


def _with_json_values(record: dict) -> dict:
    return {k: v if _is_json(v) else str(v) for k, v in record.items()}


def _check_rejections(contract: Contract, counts: BatchCounts, rejections: list[Rejection]) -> None:
    if counts.rejected > counts.read * contract.max_reject_ratio:
        raise QualityGateFailed(
            f"{contract.dataset}: {counts.rejected} of {counts.read} records rejected "
            f"(limit {contract.max_reject_ratio:.1%}), first reason: {rejections[0].reasons[0]}"
        )


def ingest(settings: Settings, contract: Contract, interval: Window, run_id: str) -> BatchCounts:
    dsn = settings.warehouse_dsn
    watermark = warehouse.read_watermark(dsn, contract.dataset)
    window = plan_window(contract, watermark, interval)
    batch_id = warehouse.open_batch(dsn, run_id, contract.dataset, window)
    context = {"dataset": contract.dataset, "run_id": run_id, "batch_id": batch_id}
    counts = BatchCounts()
    rejections: list[Rejection] = []

    logger.info("batch started", extra={**context, "start": window.start, "end": window.end})
    try:
        with psycopg.connect(dsn) as conn:
            warehouse.lock_dataset(conn, contract.dataset, batch_id)
            if contract.strategy == "full_snapshot" and watermark and interval.end < watermark:
                # The source only knows its present state; loading it as the past would lie.
                warehouse.close_batch(conn, batch_id, "skipped", counts, "older than last snapshot")
                logger.warning("snapshot skipped", extra=context)
                return counts
            _load(settings, conn, contract, window, batch_id, counts, rejections)
            warehouse.close_batch(conn, batch_id, "succeeded", counts)
    except Exception as error:
        # The data transaction is already rolled back; keep the evidence in a separate one.
        with psycopg.connect(dsn) as conn:
            counts.inserted = counts.unchanged = counts.deleted = 0
            warehouse.close_batch(
                conn, batch_id, "failed", counts, f"{type(error).__name__}: {error}"
            )
            if isinstance(error, QualityGateFailed):
                warehouse.save_rejections(conn, contract.dataset, batch_id, rejections)
        logger.error("batch failed", extra={**context, "error": str(error)})
        raise
    if counts.unknown_fields:
        logger.warning(
            "fields missing from the contract",
            extra={**context, "fields": sorted(counts.unknown_fields)},
        )
    logger.info(
        "batch succeeded",
        extra={
            **context,
            "rows_read": counts.read,
            "rows_inserted": counts.inserted,
            "rows_unchanged": counts.unchanged,
            "rows_rejected": counts.rejected,
            "rows_deleted": counts.deleted,
        },
    )
    return counts


def ingest_all(
    settings: Settings, contracts: Iterable[Contract], interval: Window, run_id: str
) -> None:
    """Load independent datasets side by side; one failure does not stop the others."""
    with ThreadPoolExecutor(max_workers=MAX_PARALLEL_LOADS) as pool:
        futures = [pool.submit(ingest, settings, c, interval, run_id) for c in contracts]
    for future in futures:
        future.result()


def _load(
    settings: Settings,
    conn: psycopg.Connection,
    contract: Contract,
    window: Window,
    batch_id: int,
    counts: BatchCounts,
    rejections: list[Rejection],
) -> None:
    new_files = []
    client = None
    match contract.source["type"]:
        case "postgres":
            records = postgres.extract(settings.shop_dsn, contract, window)
        case "rest":
            client = httpx.Client(
                base_url=settings.partner_api_url,
                headers={"Authorization": f"Bearer {settings.partner_api_token}"},
                timeout=10,
            )
            api = PartnerApi(
                client,
                max_attempts=settings.http_max_attempts,
                backoff_seconds=settings.http_backoff_seconds,
                page_size=settings.http_page_size,
            )
            records = api.extract(contract, window)
        case "file":
            new_files = files.select_new(
                files.discover(settings.landing_dir, contract),
                warehouse.loaded_files(conn, contract.dataset),
                contract,
                window,
                HISTORY_START,
            )
            records = (record for file in new_files for record in files.read(file, contract))
        case other:
            raise ValueError(f"unknown source type {other!r}")

    try:
        versions = _split_records(contract, records, window.end, counts, rejections)
        warehouse.stage(conn, versions)
    finally:
        if client:
            client.close()

    _check_rejections(contract, counts, rejections)
    if contract.strategy == "full_snapshot":
        counts.inserted, counts.deleted = warehouse.apply_snapshot(
            conn, contract, batch_id, window.end
        )
    else:
        counts.inserted = warehouse.append_versions(conn, contract, batch_id)
    counts.unchanged = counts.read - counts.rejected - counts.inserted
    warehouse.save_rejections(conn, contract.dataset, batch_id, rejections)
    warehouse.register_files(conn, contract.dataset, batch_id, new_files)
    warehouse.advance_watermark(conn, contract.dataset, window.end, batch_id)
