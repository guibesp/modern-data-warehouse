# 3. Keep history in the raw layer instead of dbt snapshots

- Date: 2026-12-27
- Status: accepted

## Context

Customers and products need SCD type 2. dbt snapshots are the usual tool, but a snapshot records the state
at the moment dbt runs. It cannot be rebuilt: if the snapshot table is lost or its logic was wrong, the
history is gone. A failed night also merges two days of changes into one.

## Decision

Ingestion appends every observed version to `raw.<dataset>` with its effective time. The dimensions derive
their validity ranges from those versions.

## Consequences

- Every model can be dropped and rebuilt, and an integration test compares the rebuilt warehouse with the
  incrementally maintained one.
- Surrogate keys derive from the natural key and the effective time, so they survive a rebuild.
- Raw tables grow with each observed change.
- Changes that happen and are overwritten between two extractions are still invisible. Only change data
  capture would see them.
