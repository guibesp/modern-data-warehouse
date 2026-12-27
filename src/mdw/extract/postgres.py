"""Reads store tables through a read-only role.

The lower limit applies to the modification time and the upper limit to the creation time. Rows keep
changing while the extraction runs: with an upper limit on the modification time, an order placed
before the limit and paid just after it would be left out while its lines were loaded.
"""

from __future__ import annotations

from collections.abc import Iterator

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from mdw.contracts import Contract
from mdw.extract.base import SourceRecord, SourceUnavailable, Window


def extract(dsn: str, contract: Contract, window: Window) -> Iterator[SourceRecord]:
    table = contract.source["table"]
    # SELECT * on purpose: columns missing from the contract are reported as drift, not hidden.
    query = sql.SQL("SELECT * FROM {}").format(sql.Identifier(*table.split(".")))
    parameters: tuple = ()
    if contract.cursor:
        query += sql.SQL(" WHERE {} >= %s AND {} < %s").format(
            sql.Identifier(contract.cursor), sql.Identifier(contract.created)
        )
        parameters = (window.start, window.end)
    try:
        with (
            psycopg.connect(dsn, row_factory=dict_row) as conn,
            conn.cursor(name="mdw_extract") as cursor,
        ):
            cursor.itersize = 5000
            for row in cursor.execute(query, parameters):
                yield SourceRecord(row, reference=table)
    except psycopg.OperationalError as error:
        raise SourceUnavailable(f"{table}: {type(error).__name__}") from error
