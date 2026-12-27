# Runbook

## Requirements

Docker with Compose 2.24 or newer, about 4 GB of memory for containers, and Python 3.12+ on the host for the
demo script. The first build takes several minutes.

## Demo

```shell
python scripts/demo.py up
python scripts/demo.py history
python scripts/demo.py results
python scripts/demo.py scenario corrupt-file
python scripts/demo.py down
```

`up` copies `.env.example` to `.env`. Change the ports there if 55432, 58000 or 58080 are taken. Airflow answers
at <http://127.0.0.1:58080> without a login; every port is bound to the loopback interface.

## Everyday commands

| Goal | Command |
| --- | --- |
| Simulate up to a day | `docker compose run --rm simulator advance --to 2026-10-05` |
| Whole pipeline without Airflow | `docker compose run --rm platform mdw run --date 2026-10-05` |
| Load some datasets | `docker compose run --rm platform mdw ingest payments orders --date 2026-10-05` |
| Watermarks and last batches | `docker compose run --rm platform mdw status` |
| Rebuild every model | `docker compose run --rm platform mdw transform --full-refresh` |
| SQL console | `docker compose exec postgres psql -U postgres warehouse` |
| dbt docs | `docker compose run --rm -p 127.0.0.1:58081:8080 platform bash -c "dbt docs generate --project-dir dbt && dbt docs serve --host 0.0.0.0 --project-dir dbt"` |

Do not use `mdw run` while a DAG run is active.

## Failures

| Symptom | Meaning | Action |
| --- | --- | --- |
| `SourceUnavailable` | the API or database did not answer after the retries | clear the task when it is back |
| `wait_for_deliveries` keeps rescheduling | a daily file is missing | ask the provider; the run continues when it arrives |
| `QualityGateFailed` | the batch breaks its contract | read `ops.rejected_record`; load a corrected file or change the contract |
| `ImmutableFileChanged` | a loaded file was rewritten | ask for the correction as a new revision |
| `ReconciliationFailed` | the store and the raw layer differ | compare the keys; clear an old interval to read it again. Physical deletes need a decision |
| `TransformationFailed` | a model or data test failed | failing rows are in the schema `test_failures` |
| Batch `running` without a process | the process was killed | run it again; the entry becomes `abandoned` |

Clearing failed tasks is always safe, since each task is idempotent for its interval.

## Development

```shell
python -m venv .venv
.venv/bin/pip install -e ".[dev]"            # Windows: .venv\Scripts\pip
docker compose --profile test up -d --wait test-postgres
export MDW_TEST_ADMIN_DSN=postgresql://postgres:test@127.0.0.1:55433/postgres
pytest -n 4 --dist worksteal
```

Before a push, `sh scripts/check_publishable.sh` checks author, trailers and secrets.
