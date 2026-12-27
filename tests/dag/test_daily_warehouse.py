"""Runs inside the platform image, where Airflow is installed; see the CI workflow."""

from pathlib import Path

import pytest
from airflow.dag_processing.dagbag import DagBag

from mdw.contracts import load_contracts

ROOT = Path(__file__).parents[2]


@pytest.fixture(scope="module")
def dag():
    bag = DagBag(dag_folder=ROOT / "dags")
    assert bag.import_errors == {}
    return bag.dags["daily_warehouse"]


def test_every_contract_has_an_ingestion_task(dag):
    tasks = {t.removeprefix("ingestion.") for t in dag.task_ids if t.startswith("ingestion.")}
    assert tasks == set(load_contracts(ROOT / "contracts"))


def test_models_are_built_only_after_every_load_was_reconciled(dag):
    upstream = dag.get_task("build_staging").get_flat_relative_ids(upstream=True)
    assert {t for t in dag.task_ids if t.startswith("ingestion.")} < upstream
    assert {"wait_for_deliveries", "reconcile", "check_sources"} < upstream


def test_publication_is_the_last_step(dag):
    assert dag.get_task("export").downstream_task_ids == set()
    assert dag.get_task("export").upstream_task_ids == {"build_marts"}


def test_runs_never_overlap(dag):
    assert dag.max_active_runs == 1


def test_schedule_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("MDW_DAG_SCHEDULE", "0 0 * * *")
    scheduled = DagBag(dag_folder=ROOT / "dags").dags["daily_warehouse"]
    assert scheduled.timetable.summary == "0 0 * * *"
    monkeypatch.delenv("MDW_DAG_SCHEDULE")
    triggered = DagBag(dag_folder=ROOT / "dags").dags["daily_warehouse"]
    assert not triggered.timetable.can_be_scheduled
