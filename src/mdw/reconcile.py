"""Compares source tables with the raw layer, independently of how the data was loaded.

Incremental extraction cannot see rows that were physically deleted, or changed without touching the
cursor. Comparing counts and totals up to the watermark exposes both.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from decimal import Decimal

import psycopg
from psycopg import sql

from mdw.config import Settings
from mdw.contracts import Contract
from mdw.warehouse import raw_table

logger = logging.getLogger(__name__)


class ReconciliationFailed(RuntimeError):
    pass


def _source_values(conn: psycopg.Connection, contract: Contract, cutoff) -> list[Decimal]:
    measures = [
        sql.SQL("coalesce(sum({}), 0)").format(sql.Identifier(name))
        for name in contract.reconcile["measures"]
    ]
    query = sql.SQL("SELECT {values} FROM {table} WHERE {time} < %s").format(
        values=sql.SQL(", ").join([sql.SQL("count(*)"), *measures]),
        table=sql.Identifier(*contract.source["table"].split(".")),
        time=sql.Identifier(contract.reconcile["time_field"]),
    )
    return list(conn.execute(query, (cutoff,)).fetchone())


def _warehouse_values(conn: psycopg.Connection, contract: Contract, cutoff) -> list[Decimal]:
    measures = [
        sql.SQL("coalesce(sum((payload ->> {})::numeric), 0)").format(sql.Literal(name))
        for name in contract.reconcile["measures"]
    ]
    query = sql.SQL(
        """
        SELECT {values}
        FROM (
            SELECT DISTINCT ON (_record_key) payload FROM {table}
            ORDER BY _record_key, _effective_at DESC, _raw_id DESC
        ) AS latest
        WHERE (payload ->> {time})::timestamptz < %s
        """
    ).format(
        values=sql.SQL(", ").join([sql.SQL("count(*)"), *measures]),
        table=raw_table(contract),
        time=sql.Literal(contract.reconcile["time_field"]),
    )
    return list(conn.execute(query, (cutoff,)).fetchone())


def reconcile(settings: Settings, contracts: Iterable[Contract], run_id: str) -> None:
    differences = []
    with (
        psycopg.connect(settings.warehouse_dsn) as warehouse,
        psycopg.connect(settings.shop_dsn) as shop,
    ):
        for contract in contracts:
            if not contract.reconcile:
                continue
            cutoff = warehouse.execute(
                "SELECT loaded_until FROM ops.watermark WHERE dataset = %s", (contract.dataset,)
            ).fetchone()
            if cutoff is None:
                raise ReconciliationFailed(f"{contract.dataset} was never loaded")
            names = ["records", *contract.reconcile["measures"]]
            expected = _source_values(shop, contract, cutoff[0])
            actual = _warehouse_values(warehouse, contract, cutoff[0])
            for name, source, loaded in zip(names, expected, actual, strict=True):
                warehouse.execute(
                    """
                    INSERT INTO ops.reconciliation
                        (run_id, dataset, measure, cutoff, source_value, warehouse_value)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (run_id, dataset, measure) DO UPDATE
                    SET cutoff = EXCLUDED.cutoff, source_value = EXCLUDED.source_value,
                        warehouse_value = EXCLUDED.warehouse_value, checked_at = clock_timestamp()
                    """,
                    (run_id, contract.dataset, name, cutoff[0], source, loaded),
                )
                if source != loaded:
                    differences.append(
                        f"{contract.dataset}.{name}: source {source}, warehouse {loaded}"
                    )
    logger.info("reconciliation finished", extra={"run_id": run_id, "differences": differences})
    if differences:
        raise ReconciliationFailed("; ".join(differences))
