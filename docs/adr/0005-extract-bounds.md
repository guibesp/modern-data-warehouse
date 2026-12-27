# 5. Bound table extracts by modification below and creation above

- Date: 2026-12-27
- Status: accepted

## Context

The first version extracted rows with `updated_at` inside the interval. The reconciliation step failed on
the first Airflow run: an order placed before midnight and paid after it had already left the interval when
the extraction ran, while its lines, which never change, were still inside. The order appeared one day later,
and until then its lines had no header. Any source that keeps working during the extraction has this
problem.

## Decision

For database tables, read `updated_at >= start AND created < end`, where each contract names the creation
column.

## Consequences

- The set of orders, lines and customers for an interval is complete and mutually consistent.
- A row may already carry a state newer than the interval. The next run reads the same version again and
  ignores it.
- `test_source_that_moved_past_the_interval_still_loads_consistently` protects this behaviour.
