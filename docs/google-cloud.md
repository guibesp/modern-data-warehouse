# Adapting the platform to Google Cloud

Nothing in this repository was deployed to a cloud. This page records how the design would change.

| Here | Google Cloud | What changes |
| --- | --- | --- |
| Landing folder | Cloud Storage | object generation replaces the checksum; events can trigger the run |
| `mdw` tasks | Cloud Run jobs started by Cloud Composer | same package, one job execution per dataset |
| PostgreSQL warehouse | BigQuery | see below |
| `ops` tables | Cloud SQL or Firestore | small transactional state does not suit BigQuery |
| `.env` | Secret Manager and service accounts | no static database passwords |

**Loading.** BigQuery has no unique constraint to rely on. Each batch would go to its own staging table with a
load job and then into raw with a `MERGE` on key, effective time and hash. The watermark would move only after
the `MERGE` succeeds. A crash between both repeats the batch, which the `MERGE` makes harmless. The guarantee
stays, but it comes from repetition instead of a shared transaction.

**Modelling.** The dbt project needs `dbt-bigquery` and other SQL in the macros of
[`modelling.sql`](../dbt/macros/modelling.sql): `DISTINCT ON` becomes `QUALIFY ROW_NUMBER()`, `->>` becomes
`JSON_VALUE`, and `FILTER` becomes `COUNTIF` or `IF` inside the aggregate. `GREATEST` returns null in BigQuery
when any argument is null, so `_input_loaded_at` would need `COALESCE`.

**Cost.** Billing depends on bytes read. Raw tables would be partitioned by load date and facts by business
date, clustered by the join keys. The incremental filter would have to select changed keys from recent raw
partitions first, since the present approach scans the staging views.
