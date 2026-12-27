from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any


class SourceUnavailable(RuntimeError):
    """The source did not answer correctly even after the retries."""


class SourceNotReady(RuntimeError):
    """The source answered, but the data expected for the window is not there yet."""


@dataclass(frozen=True)
class Window:
    """Half-open interval [start, end) in UTC."""

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        if self.start >= self.end:
            raise ValueError(f"empty window: {self.start} >= {self.end}")


@dataclass(frozen=True)
class SourceRecord:
    payload: Mapping[str, Any]
    reference: str
    parse_error: str | None = None
