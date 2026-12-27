"""Command line for the simulated sources and their incidents."""

from __future__ import annotations

import argparse
import os
from datetime import date
from pathlib import Path

from source_simulator import incidents, publish

DEFAULT_SEED = 20260701
DEFAULT_START = date(2026, 7, 1)

FILE_INCIDENTS = {
    "hold-inventory": incidents.hold_inventory,
    "release-inventory": incidents.release_inventory,
    "corrupt-inventory": incidents.corrupt_inventory,
    "correct-inventory": incidents.correct_inventory,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="shop-sim", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    advance = commands.add_parser("advance", help="simulate the store until a day, inclusive")
    advance.add_argument("--to", type=date.fromisoformat, required=True)
    advance.add_argument("--seed", type=int, default=DEFAULT_SEED)
    advance.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)

    outage = commands.add_parser("outage", help="make the partner API fail")
    outage.add_argument("--requests", type=int, required=True)

    for name, function in FILE_INCIDENTS.items():
        incident = commands.add_parser(name, help=function.__doc__)
        incident.add_argument("--day", type=date.fromisoformat, required=True)

    args = parser.parse_args(argv)
    landing = Path(os.environ.get("MDW_LANDING_DIR", "data/landing"))
    if args.command == "advance":
        dsn = os.environ["SIM_SHOP_DSN"]
        days = publish.advance_to(dsn, landing, args.seed, args.start, args.to)
        print(f"published {days} day(s); sources are at {args.to}")
    elif args.command == "outage":
        incidents.start_outage(
            os.environ["PARTNER_API_URL"], os.environ["PARTNER_API_TOKEN"], args.requests
        )
        print(f"the partner API will fail {args.requests} request(s)")
    else:
        FILE_INCIDENTS[args.command](landing, args.day)
        print(f"{args.command}: {args.day}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
