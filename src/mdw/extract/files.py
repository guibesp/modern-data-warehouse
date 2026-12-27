"""Finds and reads delivery files.

Files are immutable and identified by name. The manifest of files already loaded decides what is
new, so a late file or a correction for an old day is picked up by the next run.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from mdw.contracts import Contract
from mdw.extract.base import SourceNotReady, SourceRecord, Window


class ImmutableFileChanged(RuntimeError):
    """A file that was already loaded has different content now."""


@dataclass(frozen=True)
class DeliveryFile:
    path: Path
    day: date
    revision: int
    sha256: str

    @property
    def name(self) -> str:
        return self.path.name


def discover(landing: Path, contract: Contract) -> list[DeliveryFile]:
    pattern = contract.source["pattern"]
    folder, _, name = pattern.rpartition("/")
    expression = re.compile(
        re.escape(name)
        .replace(r"\{date\}", r"(?P<date>\d{4}-\d{2}-\d{2})")
        .replace(r"\{revision\}", r"(?P<revision>\d+)")
    )
    files = []
    for path in (landing / folder).glob("*"):
        if match := expression.fullmatch(path.name):
            groups = match.groupdict()
            files.append(
                DeliveryFile(
                    path=path,
                    day=date.fromisoformat(groups["date"]),
                    revision=int(groups.get("revision") or 1),
                    sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                )
            )
    return sorted(files, key=lambda file: (file.day, file.revision))


def missing_days(files: Iterable[DeliveryFile], first: date, end: date) -> list[date]:
    """Days in [first, end) without any delivery."""
    delivered = {file.day for file in files}
    days = (first + timedelta(days=n) for n in range((end - first).days))
    return [day for day in days if day not in delivered]


def select_new(
    files: list[DeliveryFile],
    loaded: Mapping[str, str],
    contract: Contract,
    window: Window,
    history_start: date,
) -> list[DeliveryFile]:
    """Pick files not loaded yet, refusing gaps in the calendar and rewritten files."""
    available = [file for file in files if file.day < window.end.date()]
    for file in available:
        if loaded.get(file.name, file.sha256) != file.sha256:
            raise ImmutableFileChanged(f"{file.name} changed after it was loaded")
    if contract.require_daily:
        # Days before the window were already required by the runs that loaded them.
        first_day = max(window.start.date(), history_start)
        missing = missing_days(available, first_day, window.end.date())
        if missing:
            raise SourceNotReady(
                f"{contract.dataset}: {len(missing)} missing file(s), first is {missing[0]}"
            )
    # A correction replaces the original, unless the original was loaded before it arrived.
    latest = {file.day: file for file in available}
    return [file for file in latest.values() if file.name not in loaded]


def read(file: DeliveryFile, contract: Contract) -> Iterator[SourceRecord]:
    if contract.source["format"] == "csv":
        with file.path.open(encoding="utf-8", newline="") as handle:
            for number, row in enumerate(
                csv.DictReader(handle, delimiter=contract.source["delimiter"]), start=2
            ):
                reference = f"{file.name}:{number}"
                if None in row or None in row.values():
                    values = {str(k): v for k, v in row.items() if k is not None}
                    yield SourceRecord(values, reference, "wrong number of columns")
                else:
                    yield SourceRecord(row, reference)
        return
    with file.path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            reference = f"{file.name}:{number}"
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                payload = None
            if isinstance(payload, dict):
                yield SourceRecord(payload, reference)
            else:
                yield SourceRecord({"line": line.rstrip("\n")}, reference, "not a JSON object")
