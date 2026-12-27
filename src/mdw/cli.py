"""Command line of the platform. Airflow and the demo use the same functions."""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, date, datetime, time, timedelta

from mdw import logs, transform, warehouse
from mdw.config import ConfigurationError, Settings
from mdw.contracts import Contract, load_contracts
from mdw.export import export_package
from mdw.extract import SourceNotReady, SourceUnavailable, Window
from mdw.extract.files import ImmutableFileChanged
from mdw.ingest import ingest_all
from mdw.reconcile import ReconciliationFailed, reconcile
from mdw.status import print_status
from mdw.transform import TransformationFailed
from mdw.warehouse import QualityGateFailed

EXPECTED_FAILURES = (
    ConfigurationError,
    ImmutableFileChanged,
    QualityGateFailed,
    ReconciliationFailed,
    SourceNotReady,
    SourceUnavailable,
    TransformationFailed,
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

    run = commands.add_parser("run", help="execute the whole pipeline for one UTC day")
    run.add_argument("--date", type=date.fromisoformat, required=True)

    build = commands.add_parser("transform", help="build and test the dbt models")
    build.add_argument("--full-refresh", action="store_true")

    commands.add_parser("reconcile", help="compare the store with the raw layer")
    commands.add_parser("export", help="write the package for the portfolio site")
    commands.add_parser("status", help="show watermarks and recent batches")
    return parser


def _execute(args: argparse.Namespace, settings: Settings, contracts: dict[str, Contract]) -> None:
    run_id = f"cli__{args.command}__{datetime.now(UTC):%Y%m%dT%H%M%S}"
    match args.command:
        case "init":
            warehouse.initialise(settings.warehouse_dsn, contracts.values())
        case "ingest":
            if unknown := set(args.datasets) - set(contracts):
                raise ConfigurationError(f"no contract for {sorted(unknown)}")
            selected = [contracts[name] for name in args.datasets or contracts]
            ingest_all(settings, selected, day_interval(args.date), run_id)
        case "transform":
            transform.build_all(settings, args.full_refresh)
        case "reconcile":
            reconcile(settings, contracts.values(), run_id)
        case "export":
            print(export_package(settings))
        case "status":
            print_status(settings.warehouse_dsn)
        case "run":
            warehouse.initialise(settings.warehouse_dsn, contracts.values())
            ingest_all(settings, contracts.values(), day_interval(args.date), run_id)
            reconcile(settings, contracts.values(), run_id)
            transform.build_all(settings)
            export_package(settings)


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    logs.configure()
    try:
        settings = Settings.from_env()
        contracts = load_contracts(settings.contracts_dir)
        _execute(args, settings, contracts)
    except EXPECTED_FAILURES as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
