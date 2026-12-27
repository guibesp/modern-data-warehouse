# 6. One Airflow task per dataset and per dbt layer

- Date: 2026-12-27
- Status: accepted

## Context

dbt can run as one task, as one task per model (for example with Astronomer Cosmos) or as something in
between. Its dependencies also conflict with Airflow's constraints.

## Decision

Ingestion has one task per dataset, because each can fail and be retried alone. dbt runs as a subprocess in
its own virtual environment, with one task per layer.

## Consequences

- A failed test in `core` stops `marts` and `export`, and the Airflow graph stays readable.
- A failed model is not visible as its own task; the dbt log inside the layer task names it. With many more
  models, or teams owning different ones, Cosmos would be worth its parsing cost.
- Each dbt invocation costs a few seconds of start-up.
