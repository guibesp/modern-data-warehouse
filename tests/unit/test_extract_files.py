from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from mdw.contracts import load_contracts
from mdw.extract import SourceNotReady, Window
from mdw.extract.files import ImmutableFileChanged, discover, read, select_new

CONTRACTS = load_contracts(Path(__file__).parents[2] / "contracts")
INVENTORY, CLICKSTREAM = CONTRACTS["inventory"], CONTRACTS["clickstream"]
HISTORY_START = date(2026, 10, 1)
HEADER = "snapshot_date;warehouse_code;sku;on_hand_qty;reserved_qty\n"


def window(first: int, end: int) -> Window:
    return Window(datetime(2026, 10, first, tzinfo=UTC), datetime(2026, 10, end, tzinfo=UTC))


@pytest.fixture
def landing(tmp_path):
    (tmp_path / "inventory").mkdir()
    for day in (1, 2, 3):
        write(tmp_path, day)
    return tmp_path


def write(landing, day, revision=1, body="row\n"):
    path = landing / "inventory" / f"inventory_2026-10-{day:02}_r{revision}.csv"
    path.write_text(HEADER + body, encoding="utf-8")


def names(files):
    return [file.name for file in files]


def select(landing, loaded=None, interval=None):
    return select_new(
        discover(landing, INVENTORY), loaded or {}, INVENTORY, interval or window(1, 4),
        HISTORY_START,
    )  # fmt: skip


def test_selects_every_new_file_before_the_window_end(landing):
    assert names(select(landing, interval=window(1, 3))) == [
        "inventory_2026-10-01_r1.csv",
        "inventory_2026-10-02_r1.csv",
    ]


def test_ignores_partial_and_foreign_files(landing):
    (landing / "inventory" / ".inventory_2026-10-03_r2.csv.partial").touch()
    (landing / "inventory" / "notes.txt").touch()
    assert len(discover(landing, INVENTORY)) == 3


def test_correction_of_an_old_day_is_picked_up(landing):
    loaded = {file.name: file.sha256 for file in discover(landing, INVENTORY)}
    write(landing, day=1, revision=2)
    assert names(select(landing, loaded, window(3, 4))) == ["inventory_2026-10-01_r2.csv"]


def test_correction_replaces_an_original_that_was_never_loaded(landing):
    write(landing, day=2, revision=2)
    write(landing, day=2, revision=10)
    assert names(select(landing, interval=window(2, 3)))[-1] == "inventory_2026-10-02_r10.csv"
    assert "inventory_2026-10-02_r1.csv" not in names(select(landing))


def test_missing_day_stops_the_load(landing):
    (landing / "inventory" / "inventory_2026-10-02_r1.csv").unlink()
    with pytest.raises(SourceNotReady, match="first is 2026-10-02"):
        select(landing)


def test_rewritten_file_is_refused(landing):
    loaded = {file.name: file.sha256 for file in discover(landing, INVENTORY)}
    write(landing, day=1, body="tampered\n")
    with pytest.raises(ImmutableFileChanged):
        select(landing, loaded)


def test_malformed_lines_become_records_with_an_error(tmp_path):
    folder = tmp_path / "clickstream"
    folder.mkdir()
    (folder / "clickstream_2026-10-01.jsonl").write_text('{"event_id": "a"}\n{"event\n[1]\n')
    (file,) = discover(tmp_path, CLICKSTREAM)
    records = list(read(file, CLICKSTREAM))
    assert [record.parse_error for record in records] == [None, *["not a JSON object"] * 2]
    assert records[1].reference == "clickstream_2026-10-01.jsonl:2"


def test_csv_rows_with_the_wrong_number_of_columns_are_flagged(landing):
    write(landing, day=1, body="2026-10-01;SP01;SKU-1;5;0\n2026-10-01;SP01\n1;2;3;4;5;6\n")
    records = list(read(discover(landing, INVENTORY)[0], INVENTORY))
    assert [bool(record.parse_error) for record in records] == [False, True, True]
