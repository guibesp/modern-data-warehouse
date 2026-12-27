from datetime import UTC, datetime
from pathlib import Path

from mdw.contracts import load_contracts
from mdw.extract import Window
from mdw.ingest import BEGINNING, plan_window

CONTRACTS = load_contracts(Path(__file__).parents[2] / "contracts")


def at(day, hour=0):
    return datetime(2026, 10, day, hour, tzinfo=UTC)


def test_first_load_reads_the_whole_history():
    window = plan_window(CONTRACTS["orders"], None, Window(at(9), at(10)))
    assert window == Window(BEGINNING, at(10))


def test_regular_run_overlaps_the_previous_one_by_the_lookback():
    window = plan_window(CONTRACTS["payments"], at(9), Window(at(9), at(10)))
    assert window == Window(at(7), at(10))


def test_run_after_an_outage_covers_the_gap():
    window = plan_window(CONTRACTS["orders"], at(5), Window(at(9), at(10)))
    assert window == Window(at(4, 23), at(10))


def test_reprocessing_an_old_day_reads_that_day_again():
    window = plan_window(CONTRACTS["orders"], at(20), Window(at(9), at(10)))
    assert window == Window(at(8, 23), at(10))
