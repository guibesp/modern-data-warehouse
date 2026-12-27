"""Reproducible incidents on the source side, used by the demo and by the tests."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import httpx

from source_simulator.publish import inventory_path, write_atomically


def start_outage(api_url: str, token: str, requests: int, after: int = 0) -> None:
    """Make the partner API answer 503 to the next requests."""
    response = httpx.put(
        f"{api_url}/_simulator/faults",
        json={"status": 503, "after": after, "times": requests},
        headers={"Authorization": f"Bearer {token}"},
    )
    response.raise_for_status()


def _held(path: Path) -> Path:
    return path.with_name(f"{path.name}.held")


def hold_inventory(landing: Path, day: date) -> None:
    """The warehouse system is late: take the file away."""
    path = inventory_path(landing, day)
    path.rename(_held(path))


def release_inventory(landing: Path, day: date) -> None:
    path = inventory_path(landing, day)
    _held(path).rename(path)


def corrupt_inventory(landing: Path, day: date) -> None:
    """Turn the quantity of every fifth line into text."""
    path = inventory_path(landing, day)
    header, *rows = path.read_text(encoding="utf-8").splitlines(keepends=True)
    damaged = [_damage(row) if number % 5 == 0 else row for number, row in enumerate(rows)]
    write_atomically(path, [header, *damaged])


def _damage(row: str) -> str:
    columns = row.split(";")
    columns[3] = f"{columns[3]} un"
    return ";".join(columns)


def correct_inventory(landing: Path, day: date) -> None:
    """Deliver the repaired content as revision 2, leaving the original untouched."""
    lines = inventory_path(landing, day).read_text(encoding="utf-8").splitlines(keepends=True)
    write_atomically(
        inventory_path(landing, day, revision=2), [s.replace(" un;", ";") for s in lines]
    )
