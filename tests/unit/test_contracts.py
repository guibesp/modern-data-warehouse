from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from mdw.contracts import ContractError, load_contracts, parse_contract

CONTRACTS = Path(__file__).parents[2] / "contracts"


def document(**overrides):
    base = {
        "dataset": "orders",
        "description": "orders",
        "owner": "team",
        "source": {"type": "postgres", "table": "shop.orders"},
        "load": {"strategy": "incremental", "cursor": "updated_at", "created": "updated_at"},
        "key": ["order_id"],
        "fields": {
            "order_id": {"type": "integer", "required": True},
            "status": {"type": "string", "required": True, "allowed": ["paid", "shipped"]},
            "amount": {"type": "decimal", "min": 0},
            "updated_at": {"type": "timestamp", "required": True},
        },
    }
    return {**base, **overrides}


VALID = {
    "order_id": 1,
    "status": "paid",
    "amount": Decimal("10.50"),
    "updated_at": "2026-10-01T21:00:00-03:00",
}


def test_project_contracts_are_consistent():
    assert set(load_contracts(CONTRACTS)) == {
        "campaign_spend", "campaigns", "clickstream", "customers", "inventory",
        "order_items", "orders", "payments", "products",
    }  # fmt: skip


def test_valid_record_is_normalised_to_utc_and_text_decimals():
    clean, errors = parse_contract(document()).validate(VALID)
    assert errors == []
    assert clean == {
        "order_id": 1,
        "status": "paid",
        "amount": "10.50",
        "updated_at": "2026-10-02T00:00:00+00:00",
    }


def test_values_from_text_files_become_equal_to_typed_ones():
    contract = parse_contract(document())
    as_text = {**VALID, "order_id": "1", "amount": "10.50"}
    assert contract.validate(as_text) == contract.validate(VALID)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"order_id": None}, "order_id: missing"),
        ({"order_id": "abc"}, "order_id: not a valid integer"),
        ({"order_id": True}, "order_id: not a valid integer"),
        ({"order_id": 1.5}, "order_id: not a valid integer"),
        ({"status": "teleported"}, "status: value not allowed"),
        ({"status": 3}, "status: not a valid string"),
        ({"amount": "-0.01"}, "amount: below minimum 0"),
        ({"amount": "NaN"}, "amount: not a valid decimal"),
        ({"updated_at": "2026-10-01T21:00:00"}, "updated_at: not a valid timestamp"),
        ({"updated_at": "yesterday"}, "updated_at: not a valid timestamp"),
    ],
)
def test_invalid_values_are_reported_with_the_field_and_reason(change, reason):
    _, errors = parse_contract(document()).validate({**VALID, **change})
    assert errors == [reason]


def test_optional_field_may_be_absent():
    clean, errors = parse_contract(document()).validate(
        {k: v for k, v in VALID.items() if k != "amount"}
    )
    assert errors == []
    assert clean["amount"] is None


def test_unknown_field_is_kept_and_reported_as_drift():
    contract = parse_contract(document())
    record = {**VALID, "gift_wrap": True}
    clean, errors = contract.validate(record)
    assert errors == []
    assert clean["gift_wrap"] is True
    assert contract.unknown_fields(record) == {"gift_wrap"}


def test_effective_time_comes_from_the_cursor_or_from_the_snapshot():
    snapshot_at = datetime(2026, 10, 2, tzinfo=UTC)
    incremental = parse_contract(document())
    clean, _ = incremental.validate(VALID)
    assert incremental.effective_at(clean, snapshot_at) == datetime(2026, 10, 2, tzinfo=UTC)

    snapshot = parse_contract(document(load={"strategy": "full_snapshot"}))
    assert snapshot.effective_at(clean, snapshot_at) == snapshot_at


@pytest.mark.parametrize(
    "overrides",
    [
        {"load": {"strategy": "sometimes"}},
        {"load": {"strategy": "incremental"}},
        {"load": {"strategy": "incremental", "cursor": "modified"}},
        {"load": {"strategy": "incremental", "cursor": "updated_at"}},
        {"key": ["amount"]},
        {"key": ["unknown"]},
        {"load": {"strategy": "full_snapshot"}, "quality": {"max_reject_ratio": 0.1}},
        {"fields": {"order_id": {"type": "uuid", "required": True}}},
    ],
)
def test_inconsistent_contracts_are_refused(overrides):
    with pytest.raises(ContractError):
        parse_contract(document(**overrides))
