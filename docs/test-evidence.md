# Test evidence

Results measured on 2026-12-27. The current state is always visible in
[GitHub Actions](https://github.com/guibesp/modern-data-warehouse/actions).

## Automated tests

| Suite | Count | Needs |
| --- | ---: | --- |
| Unit: contracts, API client, files, windows, simulator, export | 62 | nothing |
| Integration: ingestion | 18 | PostgreSQL |
| Integration: transformations, reconciliation, export | 6 | PostgreSQL, dbt |
| DAG structure | 5 | platform image |
| dbt data tests | 65 | loaded warehouse |
| dbt unit tests | 3 | built models |

The first complete CI run,
[52147925930](https://github.com/guibesp/modern-data-warehouse/actions/runs/52147925930), passed in under four
minutes on clean machines. It built the images, loaded three months through Airflow, damaged a file, repaired the
day and repeated a finished run.

## Tests that carry the main claims

| Claim | Test |
| --- | --- |
| Loading twice changes nothing | `test_repeating_a_load_changes_nothing` |
| A failure between pages loads nothing | `test_outage_in_the_middle_of_the_pages_loads_nothing_and_recovers` |
| A crash before the commit leaves no data | `test_crash_before_commit_leaves_no_trace_in_the_data` |
| Payments published late are not lost | `test_lookback_recovers_payments_published_after_their_window` |
| The next run closes gaps | `test_next_run_covers_a_day_that_was_never_loaded` |
| A truncated catalogue does not delete products | `test_truncated_catalogue_does_not_delete_the_warehouse_copy` |
| Daily increments equal a full rebuild | `test_daily_increments_and_full_rebuild_produce_the_same_warehouse` compares 16 tables |
| Sales keep the attributes of their day | `test_sale_keeps_the_attributes_valid_at_purchase_time` |
| Physical deletes are noticed | `test_reconciliation_finds_rows_the_incremental_load_cannot_see` |

## Scenarios on the running stack

Executed one after the other with `scripts/demo.py`, starting from empty volumes.

| Step | Observed |
| --- | --- |
| `history` | 30 September loaded with the whole history, then 1 October as an increment |
| `scenario outage` | payments, campaigns and spend failed with `HTTP 503 after 4 attempts`; the Airflow retry loaded them |
| `scenario late-file` | no batch started while the file was missing; the run ended normally after its arrival |
| `scenario corrupt-file` | 49 of 244 records invalid, batch refused, published revenue 2,789,049.39 before and after the failure; revision 2 completed the day |
| `scenario replay` | order versions, events, order lines and revenue identical before and after: 5,503, 124,512, 8,758 and 2,810,367.59 |

At the end the warehouse held 170,250 raw record versions and 303 quarantined records, 49 of them from the
damaged file. The other 254 are navigation events without a timestamp.
