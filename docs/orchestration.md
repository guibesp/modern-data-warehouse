# Orchestration

`daily_warehouse` processes one UTC day per run on Airflow 3 with the `LocalExecutor`.

```mermaid
flowchart LR
    W[wait_for_deliveries] --> I[initialise] --> G
    subgraph G[ingestion]
        direction TB
        A[customers, products, orders, order_items]
        B[payments, campaigns, campaign_spend]
        C[inventory, clickstream]
    end
    G --> R[reconcile] --> S[check_sources] --> T[build_staging] --> U[build_core] --> V[build_marts] --> X[export]
```

| Decision | Reason |
| --- | --- |
| The sensor waits for the daily files | They are written when the store closes the day, so nothing is read too early |
| `max_active_runs=1` | Incremental models must not read raw tables while another run loads them |
| No `catchup` and no dependency on the previous day | Loads continue from the watermark, so the next run covers a failed or missing day |
| Contract breaches raise `AirflowFailException` | A retry cannot repair bad data |
| Other failures retry twice with growing delays | Outages usually end |
| Sensor in `reschedule` mode | A wait of hours does not hold a worker |
| `check_sources` before dbt | Facts join several sources, so all of them must have reached the same point |
| `export` last | The site package changes only after every model and data test has passed |

Tasks contain no logic of their own; they call the `mdw` package. `mdw run --date YYYY-MM-DD` performs the same
steps without Airflow.

## Why days do not depend on each other

An earlier version chained the days, with `catchup` and a check that the previous run had succeeded. The
corrupt-file scenario showed the flaw: after a failure, the runs of the following days occupied every active
slot while waiting, and the repaired run stayed in the queue. Raising the number of slots only moved the
deadlock. Since each load already closes gaps by itself, the dependency was removed.

A cleared run still waits while the current run is active, for example during the wait for files.

## Schedule

`MDW_DAG_SCHEDULE` holds the cron expression of the environment, such as `0 0 * * *`. It is empty in the local
stack: the simulated store has its own calendar, so the demo triggers each run with an explicit data interval.
