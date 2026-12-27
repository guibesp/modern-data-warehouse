"""Writes simulated days to the store database and to the file landing area."""

from __future__ import annotations

import csv
import json
import os
from collections.abc import Iterable, Sequence
from datetime import date
from pathlib import Path

import psycopg
from psycopg import sql

from source_simulator.clickstream import MAX_DELIVERY_DELAY_DAYS, deliver, sessions_of_day
from source_simulator.world import DayChanges, World


def _upsert(cur: psycopg.Cursor, table: str, key: Sequence[str], rows: Iterable[dict]) -> None:
    rows = [{k: v for k, v in row.items() if not k.startswith("_")} for row in rows]
    if not rows:
        return
    columns = list(rows[0])
    statement = sql.SQL(
        "INSERT INTO {table} ({columns}) VALUES ({values}) "
        "ON CONFLICT ({key}) DO UPDATE SET {updates}"
    ).format(
        table=sql.Identifier(*table.split(".")),
        columns=sql.SQL(", ").join(map(sql.Identifier, columns)),
        values=sql.SQL(", ").join(map(sql.Placeholder, columns)),
        key=sql.SQL(", ").join(map(sql.Identifier, key)),
        updates=sql.SQL(", ").join(
            sql.SQL("{0} = EXCLUDED.{0}").format(sql.Identifier(c)) for c in columns
        ),
    )
    cur.executemany(statement, rows)


def write_atomically(path: Path, lines: Iterable[str]) -> None:
    """Readers either see the complete file or no file at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f".{path.name}.partial")
    with partial.open("w", encoding="utf-8", newline="") as handle:
        handle.writelines(lines)
    os.replace(partial, path)


def inventory_path(landing: Path, day: date, revision: int = 1) -> Path:
    return landing / "inventory" / f"inventory_{day:%Y-%m-%d}_r{revision}.csv"


def clickstream_path(landing: Path, day: date) -> Path:
    return landing / "clickstream" / f"clickstream_{day:%Y-%m-%d}.jsonl"


class _CsvLines:
    """Adapter so csv.writer can feed write_atomically."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def write(self, line: str) -> None:
        self.lines.append(line)


def write_inventory(path: Path, rows: list[dict]) -> None:
    buffer = _CsvLines()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), delimiter=";", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    write_atomically(path, buffer.lines)


def initialise(dsn: str) -> None:
    ddl = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(dsn) as conn:
        conn.execute(ddl)


def last_published_day(dsn: str) -> date | None:
    with psycopg.connect(dsn) as conn:
        row = conn.execute("SELECT last_day FROM partner.simulation").fetchone()
    return row[0] if row else None


def _publish_database(conn: psycopg.Connection, world: World, changes: DayChanges) -> None:
    with conn.transaction(), conn.cursor() as cur:
        _upsert(cur, "shop.customers", ["customer_id"], changes.customers.values())
        _upsert(cur, "shop.products", ["product_id"], changes.products.values())
        cur.executemany(
            "DELETE FROM shop.products WHERE product_id = %s",
            [(product_id,) for product_id in changes.deleted_products],
        )
        _upsert(cur, "shop.orders", ["order_id"], changes.orders.values())
        _upsert(cur, "shop.order_items", ["order_item_id"], changes.order_items)
        _upsert(cur, "partner.payments", ["payment_id"], changes.payments.values())
        _upsert(cur, "partner.campaigns", ["campaign_code"], changes.campaigns.values())
        _upsert(
            cur,
            "partner.campaign_spend",
            ["campaign_code", "spend_date"],
            changes.campaign_spend.values(),
        )
        cur.execute(
            """
            INSERT INTO partner.simulation (seed, start_day, last_day) VALUES (%s, %s, %s)
            ON CONFLICT (only_row) DO UPDATE SET last_day = EXCLUDED.last_day
            """,
            (world.seed, world.start, changes.day),
        )


def advance_to(dsn: str, landing: Path, seed: int, start: date, last_day: date) -> int:
    """Publish every day up to ``last_day`` that is not published yet. Safe to repeat."""
    initialise(dsn)
    published = last_published_day(dsn)
    if published and published >= last_day:
        return 0

    world = World(seed, start)
    pending: dict[date, list[dict]] = {}
    days = 0
    with psycopg.connect(dsn, autocommit=True) as conn:
        for changes in world.run_until(last_day):
            day = changes.day
            is_new = published is None or day > published
            if is_new or (published - day).days < MAX_DELIVERY_DELAY_DAYS:
                sessions = sessions_of_day(world, changes)
                for target, events in deliver(sessions, day, seed).items():
                    pending.setdefault(target, []).extend(events)
            events_of_file = pending.pop(day, [])
            if not is_new:
                continue
            write_inventory(inventory_path(landing, day), changes.inventory)
            write_atomically(
                clickstream_path(landing, day),
                (json.dumps(event, ensure_ascii=False) + "\n" for event in events_of_file),
            )
            _publish_database(conn, world, changes)
            days += 1
    return days
