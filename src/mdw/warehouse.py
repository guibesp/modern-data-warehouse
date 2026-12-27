"""Transactional writes to the raw layer and to the control tables.

``raw.<dataset>`` is append-only and stores versions: a row says "from _effective_at on, the record
looked like this". Loading the same version again is a no-op, which makes every load repeatable.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from importlib.resources import files
from typing import Any

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from mdw.contracts import Contract
from mdw.extract.base import Window
from mdw.extract.files import DeliveryFile


class QualityGateFailed(RuntimeError):
    """The batch breaks its contract badly enough that loading it would do harm."""


@dataclass
class BatchCounts:
    read: int = 0
    inserted: int = 0
    unchanged: int = 0
    rejected: int = 0
    deleted: int = 0
    unknown_fields: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class RawVersion:
    key: str
    effective_at: datetime
    payload: dict[str, Any]
    reference: str


@dataclass(frozen=True)
class Rejection:
    reference: str
    reasons: list[str]
    payload: dict[str, Any]


def canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def content_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(payload).encode()).hexdigest()


def raw_table(contract: Contract) -> sql.Identifier:
    return sql.Identifier("raw", contract.dataset)


def initialise(dsn: str, contracts: Iterable[Contract]) -> None:
    ddl = files("mdw").joinpath("warehouse.sql").read_text(encoding="utf-8")
    with psycopg.connect(dsn) as conn:
        # Concurrent CREATE ... IF NOT EXISTS can still collide in the catalogue.
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('mdw:initialise'))")
        conn.execute(ddl)
        for contract in contracts:
            conn.execute(
                sql.SQL(
                    """
                    CREATE TABLE IF NOT EXISTS {table} (
                        _raw_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                        _record_key   text NOT NULL,
                        _effective_at timestamptz NOT NULL,
                        _record_hash  text NOT NULL,
                        _is_deleted   boolean NOT NULL DEFAULT false,
                        _batch_id     bigint NOT NULL REFERENCES ops.load_batch,
                        _loaded_at    timestamptz NOT NULL,
                        _reference    text NOT NULL,
                        payload       jsonb NOT NULL,
                        UNIQUE (_record_key, _effective_at, _record_hash)
                    )
                    """
                ).format(table=raw_table(contract))
            )
            conn.execute(
                sql.SQL("CREATE INDEX IF NOT EXISTS {name} ON {table} (_loaded_at)").format(
                    name=sql.Identifier(f"{contract.dataset}_loaded_at_idx"),
                    table=raw_table(contract),
                )
            )


# -- batch bookkeeping ------------------------------------------------------------------------


def open_batch(dsn: str, run_id: str, dataset: str, window: Window) -> int:
    """Committed on its own, so a crashed load leaves a visible 'running' row behind."""
    with psycopg.connect(dsn) as conn:
        row = conn.execute(
            """
            INSERT INTO ops.load_batch (run_id, dataset, window_start, window_end, status)
            VALUES (%s, %s, %s, %s, 'running') RETURNING batch_id
            """,
            (run_id, dataset, window.start, window.end),
        ).fetchone()
    return row[0]


def close_batch(
    conn: psycopg.Connection,
    batch_id: int,
    status: str,
    counts: BatchCounts,
    error: str | None = None,
) -> None:
    conn.execute(
        """
        UPDATE ops.load_batch
        SET status = %s, rows_read = %s, rows_inserted = %s, rows_unchanged = %s,
            rows_rejected = %s, rows_deleted = %s, unknown_fields = %s, error = %s,
            finished_at = clock_timestamp()
        WHERE batch_id = %s
        """,
        (
            status,
            counts.read,
            counts.inserted,
            counts.unchanged,
            counts.rejected,
            counts.deleted,
            sorted(counts.unknown_fields),
            error,
            batch_id,
        ),
    )


def lock_dataset(conn: psycopg.Connection, dataset: str, batch_id: int) -> None:
    """Serialise loads of a dataset until the end of the transaction."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"mdw:{dataset}",))
    # Whoever held the lock is gone, so older batches still 'running' died without cleaning up.
    conn.execute(
        """
        UPDATE ops.load_batch SET status = 'abandoned', finished_at = clock_timestamp()
        WHERE dataset = %s AND status = 'running' AND batch_id < %s
        """,
        (dataset, batch_id),
    )


def read_watermark(dsn: str, dataset: str) -> datetime | None:
    with psycopg.connect(dsn) as conn:
        row = conn.execute(
            "SELECT loaded_until FROM ops.watermark WHERE dataset = %s", (dataset,)
        ).fetchone()
    return row[0] if row else None


def advance_watermark(
    conn: psycopg.Connection, dataset: str, loaded_until: datetime, batch_id: int
) -> None:
    conn.execute(
        """
        INSERT INTO ops.watermark (dataset, loaded_until, batch_id) VALUES (%s, %s, %s)
        ON CONFLICT (dataset) DO UPDATE
        SET loaded_until = EXCLUDED.loaded_until, batch_id = EXCLUDED.batch_id
        WHERE ops.watermark.loaded_until < EXCLUDED.loaded_until
        """,
        (dataset, loaded_until, batch_id),
    )


def loaded_files(conn: psycopg.Connection, dataset: str) -> dict[str, str]:
    rows = conn.execute(
        "SELECT file_name, sha256 FROM ops.loaded_file WHERE dataset = %s", (dataset,)
    )
    return dict(rows.fetchall())


def register_files(
    conn: psycopg.Connection, dataset: str, batch_id: int, new_files: Iterable[DeliveryFile]
) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO ops.loaded_file (dataset, file_name, sha256, batch_id)
            VALUES (%s, %s, %s, %s)
            """,
            [(dataset, file.name, file.sha256, batch_id) for file in new_files],
        )


def save_rejections(
    conn: psycopg.Connection, dataset: str, batch_id: int, rejections: Iterable[Rejection]
) -> None:
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO ops.rejected_record
                (dataset, record_hash, batch_id, reference, reasons, payload)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            """,
            [
                (
                    dataset,
                    content_hash(r.payload),
                    batch_id,
                    r.reference,
                    r.reasons,
                    Jsonb(r.payload),
                )
                for r in rejections
            ],
        )


# -- raw layer --------------------------------------------------------------------------------


def stage(conn: psycopg.Connection, versions: Iterable[RawVersion]) -> None:
    """Stream the batch into a session-local table; nothing is visible to readers yet."""
    conn.execute(
        """
        CREATE TEMP TABLE incoming (
            position bigint GENERATED ALWAYS AS IDENTITY,
            record_key text, effective_at timestamptz, record_hash text, reference text,
            payload jsonb
        ) ON COMMIT DROP
        """
    )
    columns = "record_key, effective_at, record_hash, reference, payload"
    with conn.cursor() as cur, cur.copy(f"COPY incoming ({columns}) FROM STDIN") as copy:
        for version in versions:
            text = canonical_json(version.payload)
            digest = hashlib.sha256(text.encode()).hexdigest()
            copy.write_row(
                (version.key, version.effective_at.isoformat(), digest, version.reference, text)
            )
    conn.execute("ANALYZE incoming")


def append_versions(conn: psycopg.Connection, contract: Contract, batch_id: int) -> int:
    """Append the versions the raw layer has not seen yet."""
    return conn.execute(
        sql.SQL(
            """
            INSERT INTO {table}
                (_record_key, _effective_at, _record_hash, _batch_id, _loaded_at, _reference,
                 payload)
            SELECT record_key, effective_at, record_hash, %s, now(), reference, payload
            FROM incoming
            ORDER BY position
            ON CONFLICT (_record_key, _effective_at, _record_hash) DO NOTHING
            """
        ).format(table=raw_table(contract)),
        (batch_id,),
    ).rowcount


def apply_snapshot(
    conn: psycopg.Connection, contract: Contract, batch_id: int, snapshot_at: datetime
) -> tuple[int, int]:
    """Compare a complete extract with the current state; append changes and tombstones."""
    names = {"table": raw_table(contract)}
    current = sql.SQL(
        """
        SELECT DISTINCT ON (_record_key) _record_key, _record_hash, _is_deleted, payload
        FROM {table}
        ORDER BY _record_key, _effective_at DESC, _raw_id DESC
        """
    ).format(**names)

    live, missing, incoming = conn.execute(
        sql.SQL(
            """
            WITH current AS ({current})
            SELECT count(*) FILTER (WHERE NOT _is_deleted),
                   count(*) FILTER (WHERE NOT _is_deleted AND NOT EXISTS (
                       SELECT FROM incoming WHERE record_key = _record_key)),
                   (SELECT count(*) FROM incoming)
            FROM current
            """
        ).format(current=current)
    ).fetchone()
    if incoming == 0:
        raise QualityGateFailed(f"{contract.dataset}: the snapshot is empty")
    if live and missing / live > contract.max_delete_ratio:
        raise QualityGateFailed(
            f"{contract.dataset}: snapshot would delete {missing} of {live} records"
        )

    inserted = conn.execute(
        sql.SQL(
            """
            WITH current AS ({current})
            INSERT INTO {table}
                (_record_key, _effective_at, _record_hash, _batch_id, _loaded_at, _reference,
                 payload)
            SELECT i.record_key, i.effective_at, i.record_hash, %s, now(), i.reference, i.payload
            FROM incoming AS i
            LEFT JOIN current AS c ON c._record_key = i.record_key
            WHERE c._record_key IS NULL OR c._is_deleted OR c._record_hash <> i.record_hash
            ORDER BY i.position
            ON CONFLICT (_record_key, _effective_at, _record_hash) DO NOTHING
            """
        ).format(current=current, **names),
        (batch_id,),
    ).rowcount
    deleted = conn.execute(
        sql.SQL(
            """
            WITH current AS ({current})
            INSERT INTO {table}
                (_record_key, _effective_at, _record_hash, _is_deleted, _batch_id, _loaded_at,
                 _reference, payload)
            SELECT _record_key, %s, 'deleted', true, %s, now(), 'absent from snapshot', payload
            FROM current AS c
            WHERE NOT c._is_deleted
              AND NOT EXISTS (SELECT FROM incoming WHERE record_key = c._record_key)
            """
        ).format(current=current, **names),
        (snapshot_at, batch_id),
    ).rowcount
    return inserted, deleted
