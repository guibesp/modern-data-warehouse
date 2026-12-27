"""Plain-text view of the control tables."""

from __future__ import annotations

from collections.abc import Sequence

import psycopg


def print_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> None:
    cells = [[("" if v is None else str(v)) for v in row] for row in rows]
    widths = [max(map(len, column)) for column in zip(headers, *cells, strict=True)]
    for line in [headers, ["-" * w for w in widths], *cells]:
        print("  ".join(value.ljust(width) for value, width in zip(line, widths, strict=True)))


def print_query(conn: psycopg.Connection, query: str) -> None:
    cursor = conn.execute(query)
    print_table([column.name for column in cursor.description], cursor.fetchall())


def print_status(dsn: str) -> None:
    with psycopg.connect(dsn) as conn:
        conn.execute("SET TIME ZONE 'UTC'")
        print_query(
            conn,
            """
            SELECT DISTINCT ON (b.dataset)
                b.dataset, to_char(w.loaded_until, 'YYYY-MM-DD HH24:MI') AS loaded_until,
                b.status AS last_status, b.rows_read AS read, b.rows_inserted AS inserted,
                b.rows_unchanged AS unchanged, b.rows_rejected AS rejected,
                b.rows_deleted AS deleted, left(b.error, 80) AS error
            FROM ops.load_batch AS b
            LEFT JOIN ops.watermark AS w USING (dataset)
            ORDER BY b.dataset, b.batch_id DESC
            """,
        )
