"""Daily load of the e-commerce warehouse.

The DAG only decides order, retries and concurrency. Every task calls a function of the ``mdw``
package that is idempotent for its data interval, so any task can be cleared and executed again.

A run starts loading when the daily files of its interval arrived. They are written when the store
closes the day, so their presence also means that the database and the API are complete.

Every load continues from its watermark, so a run also covers earlier days that failed or never ran.

MDW_DAG_SCHEDULE holds the cron expression; without it, runs are triggered with an explicit
interval, as the demo does because the simulated store has its own calendar.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta

from airflow.sdk import dag, task, task_group
from airflow.sdk.exceptions import AirflowFailException
from airflow.timetables.interval import CronDataIntervalTimetable

CRON = os.environ.get("MDW_DAG_SCHEDULE")

DATASETS = [
    "customers",
    "products",
    "orders",
    "order_items",
    "payments",
    "campaigns",
    "campaign_spend",
    "inventory",
    "clickstream",
]


@dag(
    dag_id="daily_warehouse",
    schedule=CronDataIntervalTimetable(CRON, timezone="UTC") if CRON else None,
    start_date=datetime(2026, 9, 30),
    # The next run closes any gap by itself.
    catchup=False,
    # Incremental models assume that nothing is loading while they read the raw layer.
    max_active_runs=1,
    max_active_tasks=3,
    default_args={
        "owner": "data-engineering",
        "retries": 2,
        "retry_delay": timedelta(seconds=30),
        "retry_exponential_backoff": True,
        "max_retry_delay": timedelta(minutes=10),
        "execution_timeout": timedelta(minutes=20),
    },
    tags=["warehouse"],
    doc_md=__doc__,
)
def daily_warehouse():
    @task.sensor(mode="reschedule", poke_interval=15, timeout=timedelta(hours=12), retries=0)
    def wait_for_deliveries(data_interval_start=None, data_interval_end=None) -> bool:
        from mdw.config import Settings
        from mdw.contracts import load_contracts
        from mdw.extract.files import discover, missing_days

        settings = Settings.from_env()
        return not any(
            missing_days(
                discover(settings.landing_dir, contract),
                data_interval_start.date(),
                data_interval_end.date(),
            )
            for contract in load_contracts(settings.contracts_dir).values()
            if contract.require_daily
        )

    @task
    def initialise() -> None:
        from mdw import warehouse
        from mdw.config import Settings
        from mdw.contracts import load_contracts

        settings = Settings.from_env()
        contracts = load_contracts(settings.contracts_dir)
        if set(contracts) != set(DATASETS):
            raise AirflowFailException("the DAG and the contracts list different datasets")
        warehouse.initialise(settings.warehouse_dsn, contracts.values())

    @task
    def ingest(dataset: str, data_interval_start=None, data_interval_end=None, run_id=None) -> dict:
        from mdw import logs
        from mdw.config import Settings
        from mdw.contracts import load_contracts
        from mdw.extract import Window
        from mdw.extract.files import ImmutableFileChanged
        from mdw.ingest import ingest as load
        from mdw.warehouse import QualityGateFailed

        logs.configure()
        settings = Settings.from_env()
        contract = load_contracts(settings.contracts_dir)[dataset]
        try:
            counts = load(
                settings, contract, Window(data_interval_start, data_interval_end), run_id
            )
        except (ImmutableFileChanged, QualityGateFailed) as error:
            # Retrying cannot repair the data; someone has to look at the source.
            raise AirflowFailException(str(error)) from error
        return {"read": counts.read, "inserted": counts.inserted, "rejected": counts.rejected}

    @task_group
    def ingestion():
        for dataset in DATASETS:
            ingest.override(task_id=dataset)(dataset)

    @task
    def reconcile(run_id=None) -> None:
        from mdw import logs
        from mdw.config import Settings
        from mdw.contracts import load_contracts
        from mdw.reconcile import reconcile as compare

        logs.configure()
        settings = Settings.from_env()
        compare(settings, load_contracts(settings.contracts_dir).values(), run_id)

    @task
    def check_sources() -> None:
        from mdw import transform
        from mdw.config import Settings

        transform.check_sources(Settings.from_env())

    @task(retries=1)
    def transform(layer: str) -> None:
        from mdw.config import Settings
        from mdw.transform import build_layer

        build_layer(Settings.from_env(), layer)

    @task
    def export() -> str:
        from mdw.config import Settings
        from mdw.export import export_package

        return str(export_package(Settings.from_env()))

    layers = [
        transform.override(task_id=f"build_{name}")(name) for name in ("staging", "core", "marts")
    ]
    (
        wait_for_deliveries()
        >> initialise()
        >> ingestion()
        >> reconcile()
        >> check_sources()
        >> layers[0]
    )
    layers[0] >> layers[1] >> layers[2] >> export()


daily_warehouse()
