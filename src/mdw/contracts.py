"""Data contracts: what each source promises, and the checks applied before anything is loaded."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import yaml

STRATEGIES = {"incremental", "full_snapshot", "file_drop"}


class ContractError(ValueError):
    """The contract file itself is inconsistent."""


def _to_integer(value: Any) -> int:
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        raise ValueError
    return int(value)


def _to_decimal(value: Any) -> str:
    number = Decimal(str(value))
    if not number.is_finite():
        raise ValueError
    return format(number, "f")


def _to_string(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError
    return value


def _to_timestamp(value: Any) -> str:
    moment = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError
    return moment.astimezone(UTC).isoformat()


def _to_date(value: Any) -> str:
    return (value if isinstance(value, date) else date.fromisoformat(value)).isoformat()


# Values are normalised to JSON-safe types, so equal records always produce equal hashes.
CONVERTERS: dict[str, Callable[[Any], Any]] = {
    "integer": _to_integer,
    "decimal": _to_decimal,
    "string": _to_string,
    "timestamp": _to_timestamp,
    "date": _to_date,
}


@dataclass(frozen=True)
class FieldRule:
    name: str
    type: str
    required: bool = False
    allowed: tuple[str, ...] | None = None
    min: float | None = None
    pii: bool = False

    def __post_init__(self) -> None:
        if self.type not in CONVERTERS:
            raise ContractError(f"{self.name}: unknown type {self.type!r}")

    def apply(self, value: Any) -> tuple[Any, str | None]:
        """Return the normalised value and, when it breaks the contract, the reason."""
        if value is None or value == "":
            return None, f"{self.name}: missing" if self.required else None
        try:
            converted = CONVERTERS[self.type](value)
        except (ValueError, TypeError, InvalidOperation):
            return value, f"{self.name}: not a valid {self.type}"
        if self.allowed is not None and converted not in self.allowed:
            return converted, f"{self.name}: value not allowed"
        if self.min is not None and Decimal(str(converted)) < Decimal(str(self.min)):
            return converted, f"{self.name}: below minimum {self.min}"
        return converted, None


@dataclass(frozen=True)
class Contract:
    dataset: str
    description: str
    owner: str
    source: Mapping[str, Any]
    strategy: str
    key: tuple[str, ...]
    fields: Mapping[str, FieldRule]
    cursor: str | None = None
    created: str | None = None
    event_time: str | None = None
    lookback: timedelta = timedelta()
    require_daily: bool = False
    max_reject_ratio: float = 0.0
    max_delete_ratio: float = 0.0
    reconcile: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.strategy not in STRATEGIES:
            raise ContractError(f"{self.dataset}: unknown strategy {self.strategy!r}")
        for name in self.key:
            if name not in self.fields or not self.fields[name].required:
                raise ContractError(f"{self.dataset}: key field {name} must be a required field")
        time_field = {"incremental": self.cursor, "file_drop": self.event_time}.get(self.strategy)
        if self.strategy != "full_snapshot" and time_field not in self.fields:
            raise ContractError(f"{self.dataset}: {self.strategy} needs a declared time field")
        reads_table = self.strategy == "incremental" and self.source["type"] == "postgres"
        if reads_table and self.created not in self.fields:
            raise ContractError(f"{self.dataset}: declare when a record is created")
        if self.strategy == "full_snapshot" and self.max_reject_ratio:
            # A rejected row would be indistinguishable from a deleted one.
            raise ContractError(f"{self.dataset}: snapshots cannot tolerate rejected rows")

    def validate(self, record: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
        """Normalise a record. Unknown fields are kept, because additive changes are allowed."""
        clean: dict[str, Any] = {k: v for k, v in record.items() if k not in self.fields}
        errors = []
        for rule in self.fields.values():
            clean[rule.name], error = rule.apply(record.get(rule.name))
            if error:
                errors.append(error)
        return clean, errors

    def unknown_fields(self, record: Mapping[str, Any]) -> set[str]:
        return set(record) - set(self.fields)

    def record_key(self, record: Mapping[str, Any]) -> str:
        return "|".join(str(record[name]) for name in self.key)

    def effective_at(self, record: Mapping[str, Any], snapshot_at: datetime) -> datetime:
        """When this version of the record became true in the source."""
        name = self.cursor or self.event_time
        if name is None:
            return snapshot_at
        moment = datetime.fromisoformat(record[name])
        return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def parse_contract(document: Mapping[str, Any]) -> Contract:
    load, quality = document["load"], document.get("quality", {})
    return Contract(
        dataset=document["dataset"],
        description=document["description"].strip(),
        owner=document["owner"],
        source=document["source"],
        strategy=load["strategy"],
        cursor=load.get("cursor"),
        created=load.get("created"),
        event_time=load.get("event_time"),
        lookback=timedelta(hours=load.get("lookback_hours", 0)),
        require_daily=load.get("require_daily", False),
        key=tuple(document["key"]),
        max_reject_ratio=quality.get("max_reject_ratio", 0.0),
        max_delete_ratio=quality.get("max_delete_ratio", 0.0),
        reconcile=document.get("reconcile"),
        fields={
            name: FieldRule(
                name=name,
                **{**rule, "allowed": tuple(rule["allowed"]) if "allowed" in rule else None},
            )
            for name, rule in document["fields"].items()
        },
    )


def load_contracts(directory: Path) -> dict[str, Contract]:
    contracts = {}
    for path in sorted(directory.glob("*.yml")):
        contract = parse_contract(yaml.safe_load(path.read_text(encoding="utf-8")))
        if contract.dataset != path.stem:
            raise ContractError(f"{path.name} declares dataset {contract.dataset!r}")
        contracts[contract.dataset] = contract
    if not contracts:
        raise ContractError(f"no contracts found in {directory}")
    return contracts
