from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from mdw.contracts import load_contracts
from mdw.extract import SourceUnavailable, Window
from mdw.extract.rest import PartnerApi

PAYMENTS = load_contracts(Path(__file__).parents[2] / "contracts")["payments"]
WINDOW = Window(datetime(2026, 10, 1, tzinfo=UTC), datetime(2026, 10, 2, tzinfo=UTC))
PAGE = {"data": [{"payment_id": "a"}], "next_page_token": None}


def extract(responses, max_attempts=4):
    """Run the extractor against scripted responses; return rows, requests and waits."""
    script, requests, waits = iter(responses), [], []

    def handler(request):
        requests.append(request)
        response = next(script)
        if isinstance(response, Exception):
            raise response
        return response

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://partner")
    api = PartnerApi(client, max_attempts, backoff_seconds=1.0, sleep=waits.append)
    try:
        rows = [record.payload for record in api.extract(PAYMENTS, WINDOW)]
    except SourceUnavailable as error:
        return error, requests, waits
    return rows, requests, waits


def test_follows_pages_and_keeps_the_window():
    first = {"data": [{"payment_id": "a"}], "next_page_token": "t1"}
    second = {"data": [{"payment_id": "b"}], "next_page_token": None}
    rows, requests, _ = extract([httpx.Response(200, json=first), httpx.Response(200, json=second)])
    assert [row["payment_id"] for row in rows] == ["a", "b"]
    assert "page_token" not in requests[0].url.params
    assert requests[1].url.params["page_token"] == "t1"
    assert requests[1].url.params["updated_since"] == "2026-10-01T00:00:00+00:00"


@pytest.mark.parametrize(
    "failure", [httpx.Response(503), httpx.Response(429), httpx.ConnectTimeout("slow")]
)
def test_transient_failures_are_retried_with_growing_delays(failure):
    rows, _, waits = extract([failure, failure, httpx.Response(200, json=PAGE)])
    assert rows == PAGE["data"]
    assert 0.5 <= waits[0] <= 1.0 <= waits[1] <= 2.0


def test_retry_after_header_is_respected():
    limited = httpx.Response(429, headers={"retry-after": "7"})
    _, _, waits = extract([limited, httpx.Response(200, json=PAGE)])
    assert waits == [7.0]


def test_gives_up_after_the_last_attempt_without_waiting_again():
    error, requests, waits = extract([httpx.Response(503)] * 3, max_attempts=3)
    assert "HTTP 503 after 3 attempts" in str(error)
    assert (len(requests), len(waits)) == (3, 2)


def test_client_errors_are_not_retried():
    error, requests, _ = extract([httpx.Response(401)])
    assert "not retryable" in str(error)
    assert len(requests) == 1
