"""Reads paginated resources from the partner API, retrying only what can be transient."""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable, Iterator

import httpx

from mdw.contracts import Contract
from mdw.extract.base import SourceRecord, SourceUnavailable, Window

logger = logging.getLogger(__name__)

TRANSIENT_STATUS = {429, 500, 502, 503, 504}
MAX_BACKOFF_SECONDS = 30.0


class PartnerApi:
    def __init__(
        self,
        client: httpx.Client,
        max_attempts: int,
        backoff_seconds: float,
        page_size: int = 500,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client
        self._max_attempts = max_attempts
        self._backoff_seconds = backoff_seconds
        self._page_size = page_size
        self._sleep = sleep

    def extract(self, contract: Contract, window: Window) -> Iterator[SourceRecord]:
        path = contract.source["path"]
        parameters = {
            "updated_since": window.start.isoformat(),
            "updated_until": window.end.isoformat(),
            "page_size": str(self._page_size),
        }
        while True:
            page = self._get(path, parameters)
            for record in page["data"]:
                yield SourceRecord(record, reference=path)
            if not page["next_page_token"]:
                return
            parameters = {**parameters, "page_token": page["next_page_token"]}

    def _get(self, path: str, parameters: dict[str, str]) -> dict:
        for attempt in range(1, self._max_attempts + 1):
            retry_after = None
            try:
                response = self._client.get(path, params=parameters)
            except httpx.TransportError as error:
                reason = type(error).__name__
            else:
                if response.is_success:
                    return response.json()
                reason = f"HTTP {response.status_code}"
                if response.status_code not in TRANSIENT_STATUS:
                    raise SourceUnavailable(f"{path}: {reason} is not retryable")
                retry_after = response.headers.get("retry-after")
            if attempt < self._max_attempts:
                delay = self._delay(attempt, retry_after)
                logger.warning(
                    "request failed, retrying",
                    extra={"path": path, "reason": reason, "attempt": attempt, "delay_s": delay},
                )
                self._sleep(delay)
        raise SourceUnavailable(f"{path}: {reason} after {self._max_attempts} attempts")

    def _delay(self, attempt: int, retry_after: str | None) -> float:
        if retry_after and retry_after.isdigit():
            return min(float(retry_after), MAX_BACKOFF_SECONDS)
        ceiling = min(self._backoff_seconds * 2 ** (attempt - 1), MAX_BACKOFF_SECONDS)
        return round(random.uniform(ceiling / 2, ceiling), 3)  # noqa: S311 - jitter
