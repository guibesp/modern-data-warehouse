"""Writes the static package consumed by the portfolio site (integration contract 0.1).

The package is assembled and validated in a temporary folder and only then swapped in, so readers
keep the last valid version when anything goes wrong.
"""

from __future__ import annotations

import json
import logging
import shutil
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import jsonschema
import psycopg
import yaml
from psycopg.rows import dict_row

from mdw.config import Settings

logger = logging.getLogger(__name__)

# Aggregates only: nothing in the package describes an individual customer.
DATASETS = {
    "sales_daily": (
        "Daily sales by channel",
        "SELECT * FROM marts.mart_sales_daily ORDER BY order_date, sales_channel",
    ),
    "category_monthly": (
        "Monthly revenue and margin by product category",
        """
        SELECT month_start, category, sum(units_sold) AS units_sold,
               sum(net_revenue) AS net_revenue, sum(gross_margin) AS gross_margin
        FROM marts.mart_product_monthly GROUP BY month_start, category
        ORDER BY month_start, category
        """,
    ),
    "campaign_monthly": (
        "Monthly spend and attributed results by campaign",
        "SELECT * FROM marts.mart_campaign_monthly ORDER BY month_start, campaign_name",
    ),
    "customer_segments": (
        "Customers and revenue by purchase segment",
        """
        SELECT customer_segment, count(*) AS customers, sum(net_revenue) AS net_revenue
        FROM marts.mart_customer_value GROUP BY customer_segment ORDER BY customer_segment
        """,
    ),
    "customer_retention": (
        "Monthly retention by first-purchase cohort",
        "SELECT * FROM marts.mart_customer_retention ORDER BY cohort_month, activity_month",
    ),
    "web_funnel_daily": (
        "Daily session funnel by device",
        "SELECT * FROM marts.mart_web_funnel_daily ORDER BY session_date, device",
    ),
}

METRICS = [
    ("Raw record versions stored", "rows", "Sum of rows in the raw layer",
     "SELECT sum(rows_inserted + rows_deleted) FROM ops.load_batch WHERE status = 'succeeded'"),
    ("Navigation events modelled", "events", "Rows in staging.stg_web__events",
     "SELECT count(*) FROM staging.stg_web__events"),
    ("Records quarantined by data contracts", "records", "Rows in ops.rejected_record",
     "SELECT count(*) FROM ops.rejected_record"),
    ("Order lines modelled", "rows", "Rows in core.fct_order_items",
     "SELECT count(*) FROM core.fct_order_items"),
    ("Days of history covered", "days", "Distinct order dates in marts.mart_sales_daily",
     "SELECT count(DISTINCT order_date) FROM marts.mart_sales_daily"),
]  # fmt: skip


def _to_json(value: object) -> object:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"cannot serialise {type(value).__name__}")


def _write_json(path: Path, content: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(content, default=_to_json, ensure_ascii=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8")


def validate_package(folder: Path, schema: dict) -> None:
    metadata = json.loads((folder / "case-study.json").read_text(encoding="utf-8"))
    checker = jsonschema.Draft202012Validator.FORMAT_CHECKER
    jsonschema.validate(metadata, schema, jsonschema.Draft202012Validator, format_checker=checker)
    for relative in [metadata["case_study"], *(a["path"] for a in metadata.get("assets", []))]:
        target = (folder / relative).resolve()
        if not target.is_relative_to(folder.resolve()) or not target.is_file():
            raise ValueError(f"package references {relative!r}, which is not part of it")


def export_package(settings: Settings) -> Path:
    source = settings.project_dir / "publication"
    metadata = yaml.safe_load((source / "metadata.yml").read_text(encoding="utf-8"))
    schema = json.loads((source / "case_study.schema.json").read_text(encoding="utf-8"))
    now = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")

    target = settings.export_dir / metadata["id"]
    building = settings.export_dir / f".{metadata['id']}.building"
    previous = settings.export_dir / f".{metadata['id']}.previous"
    for leftover in (building, previous):
        shutil.rmtree(leftover, ignore_errors=True)
    shutil.copytree(source / "assets", building / "assets")
    shutil.copy(source / "case-study.md", building / "case-study.md")

    metadata["updated_at"] = now
    metadata["metrics"] = []
    with psycopg.connect(settings.warehouse_dsn, row_factory=dict_row) as conn:
        for name, (description, query) in DATASETS.items():
            path = f"data/{name}.json"
            _write_json(building / path, conn.execute(query).fetchall())
            metadata["assets"].append(
                {
                    "path": path,
                    "description": f"{description} (synthetic data)",
                    "origin": "Generated by this project",
                    "license": "MIT",
                }
            )
        for name, unit, method, query in METRICS:
            value = next(iter(conn.execute(query).fetchone().values()))
            metadata["metrics"].append(
                {
                    "name": name,
                    "value": int(value),
                    "unit": unit,
                    "measured_at": now,
                    "method": method,
                }
            )
    _write_json(building / "case-study.json", metadata)
    validate_package(building, schema)

    if target.exists():
        target.rename(previous)
    building.rename(target)
    shutil.rmtree(previous, ignore_errors=True)
    logger.info("package exported", extra={"path": str(target), "files": len(DATASETS) + 2})
    return target
