"""Command line of the platform. Airflow and the demo use the same functions."""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, date, datetime, time, timedelta

from mdw import logs, warehouse
from mdw.config import ConfigurationError, Settings
from mdw.contracts import load_contracts
from mdw.extract import SourceNotReady, SourceUnavailable, Window
from mdw.extract.files import ImmutableFileChanged
from mdw.ingest import ingest_all
from mdw.status import print_status
from mdw.warehouse import QualityGateFailed

EXPECTED_FAILURES = (
    ConfigurationError,
    ImmutableFileChanged,
    QualityGateFailed,
    SourceNotReady,
    SourceUnavailable,
)


def day_interval(day: date) -> Window:
    start = datetime.combine(day, time(), tzinfo=UTC)
    return Window(start, start + timedelta(days=1))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mdw", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("init", help="create control and raw tables")

    load = commands.add_parser("ingest", help="load datasets for one UTC day")
    load.add_argument("datasets", nargs="*", help="default: every contract")
    load.add_argument("--date", type=date.fromisoformat, required=True)

    commands.add_parser("status", help="show watermarks and recent batches")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    logs.configure()
    try:
        settings = Settings.from_env()
        contracts = load_contracts(settings.contracts_dir)
        if args.command == "init":
            warehouse.initialise(settings.warehouse_dsn, contracts.values())
        elif args.command == "ingest":
            unknown = set(args.datasets) - set(contracts)
            if unknown:
                raise ConfigurationError(f"no contract for {sorted(unknown)}")
            run_id = f"cli__{args.date}__{datetime.now(UTC):%Y%m%dT%H%M%S}"
            selected = [contracts[name] for name in args.datasets or contracts]
            ingest_all(settings, selected, day_interval(args.date), run_id)
        elif args.command == "status":
            print_status(settings.warehouse_dsn)
    except EXPECTED_FAILURES as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
