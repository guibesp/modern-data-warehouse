# Modern Data Warehouse

[![CI](https://github.com/guibesp/modern-data-warehouse/actions/workflows/ci.yml/badge.svg)](https://github.com/guibesp/modern-data-warehouse/actions/workflows/ci.yml)

A data platform for a fictitious online store. It brings together a transactional database, a REST API and
file deliveries, keeps their history, models them as facts and dimensions and publishes tested aggregates.
Everything runs locally with Docker, on synthetic data that anyone can regenerate.

![Architecture](publication/assets/architecture.svg)

## The problem

The store's data lives in systems that do not agree with each other. The catalogue deletes products without
a trace. The payment provider publishes some updates a day late. The ad platform restates yesterday's
spend. Tracking files bring duplicates and events from days ago. A new order may be paid while the
extraction is running.

The platform answers questions such as revenue by the customer's region *at the time of purchase*, margin
with the cost valid on that day, return by campaign and stock-outs of best sellers. It also has to stay
correct when a source fails halfway.

## What to look at

| Topic | Approach | Where |
| --- | --- | --- |
| Data contracts | one YAML per dataset drives extraction, validation and quarantine | [`contracts/`](contracts), [sources](docs/sources.md) |
| Idempotent, incremental loads | rows, watermark, manifest and audit commit in one transaction | [`ingest.py`](src/mdw/ingest.py), [ingestion](docs/ingestion.md) |
| History | append-only versions in raw; SCD2 dimensions that can be rebuilt | [ADR 3](docs/adr/0003-history-in-the-raw-layer.md) |
| Dimensional model | six facts, four conformed dimensions, explicit grain | [data model](docs/data-model.md) |
| Late data | lookback at the source, recomputation in the facts | [data model](docs/data-model.md#incremental-models-and-late-data) |
| Trust | source reconciliation, dbt tests, enforced mart contracts | [`reconcile.py`](src/mdw/reconcile.py), [`dbt/tests`](dbt/tests) |
| Orchestration | Airflow decides order and retries, the package does the work | [orchestration](docs/orchestration.md) |

Two design errors were found by running the platform rather than by reading the code: an extraction window that
separated orders from their lines ([ADR 5](docs/adr/0005-extract-bounds.md)) and a chain of runs that blocked
its own recovery ([orchestration](docs/orchestration.md#why-days-do-not-depend-on-each-other)).

## Run it

Requires Docker with about 4 GB of memory and Python 3.12+ for the demo script.

```shell
git clone https://github.com/guibesp/modern-data-warehouse.git
cd modern-data-warehouse
python scripts/demo.py up         # build and start; Airflow at http://127.0.0.1:58080
python scripts/demo.py history    # three months of history, then one daily increment
python scripts/demo.py results    # example analytical queries
```

Then break it:

| Command | What happens |
| --- | --- |
| `python scripts/demo.py scenario outage` | the API fails for longer than the HTTP retries; the task retry completes the day |
| `python scripts/demo.py scenario late-file` | the stock file is missing; nothing loads until it arrives |
| `python scripts/demo.py scenario corrupt-file` | a damaged file is refused, published results stay, a correction repairs the day |
| `python scripts/demo.py scenario replay` | a finished day runs again and changes nothing |

`python scripts/demo.py down` removes the containers and volumes of this project. The [runbook](docs/runbook.md)
covers daily commands, failures and development.

## Example

[`revenue_by_region_at_purchase.sql`](queries/revenue_by_region_at_purchase.sql) compares both ways of assigning
revenue to a state, in BRL, after the demo has loaded the store until 4 October 2026. First five rows:

| State | By state at purchase | By current state |
| --- | ---: | ---: |
| SP | 994,934.89 | 981,928.55 |
| RJ | 456,360.42 | 460,412.86 |
| MG | 236,394.77 | 252,282.87 |
| PR | 222,121.71 | 218,311.03 |
| BA | 216,000.70 | 215,842.34 |

Without the history in `dim_customer`, past sales would move between states whenever a customer moves.

More in [`queries/`](queries). The numbers describe a simulated store and say nothing about a real business.

## Technology

| Choice | Reason |
| --- | --- |
| PostgreSQL 17 | transactional state and concurrent writers on a laptop ([ADR 2](docs/adr/0002-postgresql-as-local-warehouse.md)) |
| Python, `psycopg`, `httpx` | three sources do not justify a connector platform ([ADR 4](docs/adr/0004-python-ingestion-instead-of-airbyte.md)) |
| dbt Core 1.12 | dependencies, tests, contracts and documentation for the SQL |
| Apache Airflow 3.4 | retries, waiting for sources, repetition of single steps ([ADR 6](docs/adr/0006-orchestration-granularity.md)) |
| GitHub Actions | lint, unit, integration and end-to-end runs including a failure and its recovery |

BigQuery and Google Cloud are discussed in [a design note](docs/google-cloud.md). Nothing was deployed there.

## Repository

```text
contracts/              data contracts
dags/                   Airflow DAG
dbt/                    staging, core and marts models with tests
docs/                   documentation and decision records
publication/            text and diagrams of the package for the portfolio site
queries/                analytical examples
scripts/                demo and pre-push checks
src/mdw/                ingestion, reconciliation, transformation runner, export
src/source_simulator/   store, partner API, file deliveries and incidents
tests/                  unit, integration and DAG tests
```

## Further reading

[Test evidence](docs/test-evidence.md) · [Known limitations](docs/limitations.md) ·
[Integration with the portfolio site](docs/integration.md) · [Decision records](docs/adr)

## License

[MIT](LICENSE), as recorded in [ADR 1](docs/adr/0001-mit-license.md).
