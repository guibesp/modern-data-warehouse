"""Guided demo of the platform. Needs only Docker and Python 3.12+ on the host.

python scripts/demo.py up            build the images and start the stack
python scripts/demo.py history       load three months of history and one daily increment
python scripts/demo.py day           simulate the next day and wait for its run
python scripts/demo.py results       run the example queries
python scripts/demo.py scenario X    outage | late-file | corrupt-file | replay
python scripts/demo.py down          remove containers and volumes of this project
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAG = "daily_warehouse"
HISTORY_END = date(2026, 9, 30)
RUN_TIMEOUT_SECONDS = 600


# -- plumbing ---------------------------------------------------------------------------------


def compose(*arguments: str, capture: bool = False) -> str:
    result = subprocess.run(
        ["docker", "compose", *arguments],
        cwd=ROOT,
        check=True,
        text=True,
        encoding="utf-8",
        stdout=subprocess.PIPE if capture else None,
    )
    return (result.stdout or "").strip()


def simulator(*arguments: str) -> None:
    compose("--progress", "quiet", "run", "--rm", "simulator", *arguments)


def sql(query: str, database: str = "warehouse", aligned: bool = False) -> str:
    style = [] if aligned else ["-At"]
    command = ["exec", "-T", "postgres", "psql", "-U", "postgres", "-d", database, *style]
    return compose(*command, "-c", query, capture=True)


def airflow_url() -> str:
    port = "58080"
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("MDW_AIRFLOW_PORT="):
            port = line.partition("=")[2].strip()
    return f"http://127.0.0.1:{os.environ.get('MDW_AIRFLOW_PORT', port)}"


def airflow(method: str, path: str, body: dict | None = None) -> dict:
    def call(url: str, headers: dict, data: bytes | None = None, verb: str = "GET") -> dict:
        request = urllib.request.Request(url, data=data, headers=headers, method=verb)  # noqa: S310
        with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310
            return json.load(response)

    token = call(f"{airflow_url()}/auth/token", {})["access_token"]
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    data = json.dumps(body).encode() if body is not None else None
    return call(f"{airflow_url()}/api/v2/dags/{DAG}{path}", headers, data, method)


def run_id(day: date) -> str:
    return f"demo__{day}"


def trigger(day: date) -> None:
    start, end = (f"{moment}T00:00:00Z" for moment in (day, day + timedelta(days=1)))
    interval = {"logical_date": start, "data_interval_start": start, "data_interval_end": end}
    airflow("POST", "/dagRuns", {"dag_run_id": run_id(day), **interval})


def run_state(day: date) -> str:
    return airflow("GET", f"/dagRuns/{run_id(day)}")["state"]


def task_states(day: date) -> dict[str, str]:
    tasks = airflow("GET", f"/dagRuns/{run_id(day)}/taskInstances")
    return {task["task_id"]: task["state"] for task in tasks["task_instances"]}


def wait_until(description: str, condition) -> None:
    print(f"waiting: {description}", flush=True)
    deadline = time.monotonic() + RUN_TIMEOUT_SECONDS
    while not condition():
        if time.monotonic() > deadline:
            raise SystemExit(f"timed out waiting: {description}")
        time.sleep(3)


def wait_for_run(day: date, expected: str = "success") -> None:
    def finished() -> bool:
        state = run_state(day)
        if state in ("success", "failed") and state != expected:
            raise SystemExit(f"run of {day} ended as {state}: {task_states(day)}")
        return state == expected

    wait_until(f"run of {day} to end as {expected}", finished)


def clear(day: date, only_failed: bool) -> None:
    body = {"dry_run": False, "dag_run_id": run_id(day), "only_failed": only_failed}
    airflow("POST", "/clearTaskInstances", {**body, "reset_dag_runs": True})


def next_day() -> date:
    last = sql("SELECT last_day FROM partner.simulation", database="shop")
    return date.fromisoformat(last) + timedelta(days=1)


def show_batches(day: date) -> None:
    query = f"""
        SELECT dataset, status, rows_read, rows_inserted, rows_rejected, left(error, 90) AS error
        FROM ops.load_batch WHERE run_id = '{run_id(day)}' ORDER BY batch_id
    """  # noqa: S608
    print(sql(query, aligned=True))


def warehouse_totals() -> str:
    return sql(
        """
        SELECT (SELECT count(*) FROM raw.orders), (SELECT count(*) FROM raw.clickstream),
               (SELECT count(*) FROM core.fct_order_items),
               (SELECT sum(net_revenue) FROM marts.mart_sales_daily)
        """
    )


# -- steps ------------------------------------------------------------------------------------


def up() -> None:
    if not (ROOT / ".env").exists():
        shutil.copy(ROOT / ".env.example", ROOT / ".env")
    compose("build", "partner-api", "platform")
    compose("--profile", "airflow", "up", "--detach", "--wait")
    print(f"Airflow: {airflow_url()}")


def history() -> None:
    simulator("advance", "--to", str(HISTORY_END))
    wait_until("Airflow to register the DAG", _dag_exists)
    trigger(HISTORY_END)
    wait_for_run(HISTORY_END)
    day()


def _dag_exists() -> bool:
    try:
        return airflow("GET", "")["dag_id"] == DAG
    except urllib.error.HTTPError:
        return False


def day() -> None:
    target = next_day()
    simulator("advance", "--to", str(target))
    trigger(target)
    wait_for_run(target)
    show_batches(target)


def results() -> None:
    for path in sorted((ROOT / "queries").glob("*.sql")):
        query = path.read_text(encoding="utf-8")
        print(f"\n== {path.stem}\n{sql(query, aligned=True)}")


# -- scenarios --------------------------------------------------------------------------------


def outage() -> None:
    """The API fails for longer than the HTTP retries last; the task retry recovers."""
    target = next_day()
    # Three API datasets with four attempts each: enough to exhaust all of them once.
    simulator("outage", "--requests", "12")
    simulator("advance", "--to", str(target))
    trigger(target)
    wait_for_run(target)
    show_batches(target)


def late_file() -> None:
    """The stock file is late; the run waits for it instead of failing or skipping the day."""
    target = next_day()
    simulator("advance", "--to", str(target))
    simulator("hold-inventory", "--day", str(target))
    trigger(target)
    wait_until(
        "the sensor to notice the missing file",
        lambda: (
            run_state(target) == "running"
            and task_states(target).get("wait_for_deliveries") == "up_for_reschedule"
        ),
    )
    batches = sql(f"SELECT count(*) FROM ops.load_batch WHERE run_id = '{run_id(target)}'")  # noqa: S608
    print(f"batches started while the file is missing: {batches}")
    simulator("release-inventory", "--day", str(target))
    wait_for_run(target)
    show_batches(target)


def corrupt_file() -> None:
    """A damaged file fails its contract; the marts stay as they were until the correction."""
    target = next_day()
    before = warehouse_totals()
    simulator("advance", "--to", str(target))
    simulator("corrupt-inventory", "--day", str(target))
    trigger(target)
    wait_for_run(target, expected="failed")
    show_batches(target)
    revenue = [totals.rpartition("|")[2] for totals in (before, warehouse_totals())]
    print(f"published revenue before and after the failure: {revenue[0]} / {revenue[1]}")
    simulator("correct-inventory", "--day", str(target))
    clear(target, only_failed=True)
    wait_until("the run to restart", lambda: run_state(target) != "failed")
    wait_for_run(target)
    show_batches(target)


def replay() -> None:
    """Executing a finished day again must not change anything."""
    target = next_day() - timedelta(days=1)
    before = warehouse_totals()
    clear(target, only_failed=False)
    wait_until("the run to restart", lambda: run_state(target) != "success")
    wait_for_run(target)
    after = warehouse_totals()
    print(f"before: {before}\nafter:  {after}")
    if before != after:
        raise SystemExit("the replay changed the warehouse")


SCENARIOS = {
    "outage": outage,
    "late-file": late_file,
    "corrupt-file": corrupt_file,
    "replay": replay,
}


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("up", "history", "day", "results", "down"):
        commands.add_parser(name)
    commands.add_parser("scenario").add_argument("name", choices=SCENARIOS)
    args = parser.parse_args()

    if args.command == "scenario":
        print(SCENARIOS[args.name].__doc__)
        SCENARIOS[args.name]()
    elif args.command == "down":
        compose("--profile", "*", "down", "--volumes", "--remove-orphans")
    else:
        {"up": up, "history": history, "day": day, "results": results}[args.command]()


if __name__ == "__main__":
    main()
