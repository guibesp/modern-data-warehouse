# 2. PostgreSQL as the local warehouse

- Date: 2026-12-27
- Status: accepted

## Context

The platform must run on a laptop at no cost, while several Airflow tasks write at the same time. The
candidates were PostgreSQL, DuckDB and a cloud warehouse sandbox.

## Decision

Use PostgreSQL 17 for the warehouse. The same server also hosts the simulated store and the Airflow
metadata, in separate databases with separate roles.

## Consequences

- Rows, watermark, file manifest and audit entry are committed in one transaction. This is the basis of
  the recovery guarantees and would need extra coordination if state lived outside the warehouse.
- DuckDB would be faster for scans, but it accepts a single writing process, which conflicts with
  parallel ingestion tasks.
- PostgreSQL stores rows, not columns. That is adequate for hundreds of thousands of rows and would be
  the wrong choice for billions; [the Google Cloud notes](../google-cloud.md) describe the alternative.
