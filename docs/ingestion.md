# Ingestion strategy

## Raw layer

`raw.<dataset>` is append-only. A row means "from `_effective_at` on, the record looked like `payload`":

| Column | Meaning |
| --- | --- |
| `_record_key`, `_effective_at`, `_record_hash` | identity of a version; unique together |
| `_is_deleted` | the record disappeared from a full snapshot |
| `_batch_id`, `_loaded_at`, `_reference` | which attempt loaded it, when, and from which table, path or file line |
| `payload` | the normalised record as JSON |

The unique constraint makes loads idempotent: a version that is already there is ignored.

## Strategies

**Incremental.** The window starts at the watermark minus the lookback of the contract and ends at the end of
the Airflow interval. The lookback re-reads a period on purpose, to catch rows that the source published late
with an old timestamp. After an outage of several days the window covers the whole gap. Tables are bounded by
creation time at the upper end, for the reason given in [ADR 5](adr/0005-extract-bounds.md).

**Full snapshot.** `products` has neither a timestamp nor soft deletes. Every run reads it completely, appends
the versions that differ from the current state and writes a tombstone for each missing key. Re-running an old
interval is skipped, because the source can only show its present state.

**File drop.** Files are immutable and the manifest `ops.loaded_file` stores their checksum. New files of any
date are picked up, so a correction for last week needs no special command. A gap in the calendar or a
rewritten file stops the load. When revision 2 arrives before revision 1 was loaded, only revision 2 is read.

## One batch, one transaction

1. Commit an entry in `ops.load_batch` with status `running`.
2. Take an advisory lock on the dataset.
3. Stream the extract into a temporary table, validating each record.
4. Check the rejection limit, append the new versions, save rejections and file manifest, move the watermark
   and mark the batch as `succeeded`. All of this commits together.

If anything fails, step 4 is rolled back and the entry becomes `failed` with the error. If the process dies,
the entry stays `running` and the next batch of the dataset marks it as `abandoned`. In every case the remedy
is to run the same command again.

The API client retries timeouts, `429` and `5xx` with exponential backoff and jitter, up to four attempts, and
respects `Retry-After`. Other client errors fail at once. Airflow retries the whole task after that.

## Reconciliation

Incremental extraction cannot see physical deletes, nor updates that leave `updated_at` untouched. After each
load, `mdw reconcile` compares counts and totals of the store tables with the raw layer, up to the watermark.
Differences are stored in `ops.reconciliation` and stop the run before the models are built.
