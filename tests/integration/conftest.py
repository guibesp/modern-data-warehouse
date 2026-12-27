"""Isolated databases on the local Postgres and the partner API served in-process."""

import os
import shutil
import socket
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import httpx
import psycopg
import pytest
import uvicorn
from psycopg import sql

from mdw import warehouse
from mdw.cli import day_interval
from mdw.config import Settings
from mdw.contracts import Contract, load_contracts
from mdw.ingest import ingest, ingest_all
from source_simulator import publish

ROOT = Path(__file__).parents[2]
SEED, START, FIRST_LOAD = 11, date(2026, 7, 1), date(2026, 7, 12)
TOKEN = "integration-test-token"
# Neither the workers of a session nor two sessions at the same time may share databases.
RUN_ID = os.environ.get("PYTEST_XDIST_TESTRUNUID", str(os.getpid()))[:8]
PREFIX = f"mdw_test_{RUN_ID}_{os.environ.get('PYTEST_XDIST_WORKER', 'main')}"


def pytest_collection_modifyitems(items):
    for item in items:
        if Path(__file__).parent in item.path.parents:
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def admin_dsn() -> str:
    dsn = os.environ.get("MDW_TEST_ADMIN_DSN")
    if not dsn:
        pytest.skip("MDW_TEST_ADMIN_DSN is not set")
    return dsn


def _create_database(admin_dsn: str, name: str, template: str = "template1") -> str:
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )
        conn.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(
                sql.Identifier(name), sql.Identifier(template)
            )
        )
    return psycopg.conninfo.make_conninfo(admin_dsn, dbname=name)


def _drop_database(admin_dsn: str, name: str) -> None:
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )


@pytest.fixture(scope="session")
def templates(admin_dsn, tmp_path_factory) -> Iterator[Path]:
    """Twelve simulated days and an empty warehouse, copied for each test."""
    landing = tmp_path_factory.mktemp("template") / "landing"
    publish.advance_to(
        _create_database(admin_dsn, f"{PREFIX}_shop_template"), landing, SEED, START, FIRST_LOAD
    )
    warehouse.initialise(
        _create_database(admin_dsn, f"{PREFIX}_warehouse_template"),
        load_contracts(ROOT / "contracts").values(),
    )
    yield landing
    for name in ("shop", "warehouse", "shop_template", "warehouse_template"):
        _drop_database(admin_dsn, f"{PREFIX}_{name}")


@pytest.fixture(scope="session")
def partner_api() -> Iterator[str]:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    os.environ["PARTNER_API_TOKEN"] = TOKEN
    server = uvicorn.Server(
        uvicorn.Config("source_simulator.api:app", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        assert time.monotonic() < deadline, "partner API did not start"
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@dataclass
class Platform:
    """Everything a test needs to act as the operator of one isolated environment."""

    settings: Settings
    contracts: dict[str, Contract]
    source_dsn: str

    def load(self, day: date, *datasets: str) -> None:
        selected = [self.contracts[name] for name in datasets or self.contracts]
        if len(selected) == 1:
            ingest(self.settings, selected[0], day_interval(day), f"test__{day}")
        else:
            ingest_all(self.settings, selected, day_interval(day), f"test__{day}")

    def advance_sources(self, day: date) -> None:
        publish.advance_to(self.source_dsn, self.settings.landing_dir, SEED, START, day)

    def inject_fault(self, **fault: int) -> None:
        response = httpx.put(
            f"{self.settings.partner_api_url}/_simulator/faults",
            json=fault,
            headers={"Authorization": f"Bearer {TOKEN}"},
        )
        response.raise_for_status()

    def query(self, statement: str, *parameters: object) -> list[tuple]:
        with psycopg.connect(self.settings.warehouse_dsn) as conn:
            return conn.execute(statement, parameters).fetchall()

    def scalar(self, statement: str, *parameters: object):
        return self.query(statement, *parameters)[0][0]

    def source(self, statement: str, *parameters: object) -> list[tuple]:
        with psycopg.connect(self.source_dsn) as conn:
            cursor = conn.execute(statement, parameters)
            return cursor.fetchall() if cursor.description else []

    def last_batch(self, dataset: str) -> tuple[str, str | None]:
        return self.query(
            "SELECT status, error FROM ops.load_batch WHERE dataset = %s ORDER BY batch_id DESC",
            dataset,
        )[0]


@pytest.fixture(scope="session")
def dbt_workspace(tmp_path_factory) -> Path:
    """Shared by the tests of a worker, so dbt parses the project only once."""
    return tmp_path_factory.mktemp("dbt")


def _point_dbt_to(dsn: str, folder: Path, monkeypatch) -> None:
    target = psycopg.conninfo.conninfo_to_dict(dsn)
    monkeypatch.setenv("MDW_ENV", "test")
    monkeypatch.setenv("DBT_WAREHOUSE_HOST", target["host"])
    monkeypatch.setenv("DBT_WAREHOUSE_PORT", str(target["port"]))
    monkeypatch.setenv("DBT_WAREHOUSE_USER", target["user"])
    monkeypatch.setenv("DBT_WAREHOUSE_PASSWORD", target["password"])
    monkeypatch.setenv("DBT_WAREHOUSE_DBNAME", target["dbname"])
    monkeypatch.setenv("DBT_PROFILES_DIR", str(ROOT / "dbt"))
    monkeypatch.setenv("DBT_TARGET_PATH", str(folder / "target"))
    monkeypatch.setenv("DBT_LOG_PATH", str(folder / "logs"))


@pytest.fixture
def platform(admin_dsn, templates, partner_api, dbt_workspace, tmp_path, monkeypatch) -> Platform:
    landing = tmp_path / "landing"
    shutil.copytree(templates, landing)
    source_dsn = _create_database(admin_dsn, f"{PREFIX}_shop", f"{PREFIX}_shop_template")
    warehouse_dsn = _create_database(
        admin_dsn, f"{PREFIX}_warehouse", f"{PREFIX}_warehouse_template"
    )
    monkeypatch.setenv("SIM_SHOP_DSN", source_dsn)
    _point_dbt_to(warehouse_dsn, dbt_workspace, monkeypatch)
    settings = Settings(
        warehouse_dsn=warehouse_dsn,
        shop_dsn=source_dsn,
        partner_api_url=partner_api,
        partner_api_token=TOKEN,
        landing_dir=landing,
        export_dir=tmp_path / "export",
        project_dir=ROOT,
        environment="test",
        http_backoff_seconds=0.01,
        http_page_size=100,
    )
    platform = Platform(settings, load_contracts(settings.contracts_dir), source_dsn)
    platform.inject_fault(times=0)
    return platform
