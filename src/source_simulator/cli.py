"""Command line for the simulated sources."""

from __future__ import annotations

import argparse
import os
from datetime import date
from pathlib import Path

from source_simulator import publish

DEFAULT_SEED = 20260701
DEFAULT_START = date(2026, 7, 1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="shop-sim", description=__doc__)
    parser.add_argument("--to", type=date.fromisoformat, required=True, help="last day to simulate")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
    args = parser.parse_args(argv)

    landing = Path(os.environ.get("MDW_LANDING_DIR", "data/landing"))
    days = publish.advance_to(os.environ["SIM_SHOP_DSN"], landing, args.seed, args.start, args.to)
    print(f"published {days} day(s); sources are at {args.to}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
