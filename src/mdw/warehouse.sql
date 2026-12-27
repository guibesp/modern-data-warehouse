-- Control tables. Raw tables are created per contract by mdw.warehouse.
CREATE SCHEMA IF NOT EXISTS ops;
CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS ops.load_batch (
    batch_id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id          text NOT NULL,
    dataset         text NOT NULL,
    window_start    timestamptz NOT NULL,
    window_end      timestamptz NOT NULL,
    status          text NOT NULL
        CHECK (status IN ('running', 'succeeded', 'failed', 'skipped', 'abandoned')),
    rows_read       integer NOT NULL DEFAULT 0,
    rows_inserted   integer NOT NULL DEFAULT 0,
    rows_unchanged  integer NOT NULL DEFAULT 0,
    rows_rejected   integer NOT NULL DEFAULT 0,
    rows_deleted    integer NOT NULL DEFAULT 0,
    unknown_fields  text[] NOT NULL DEFAULT '{}',
    error           text,
    started_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at     timestamptz
);
CREATE INDEX IF NOT EXISTS load_batch_dataset_idx ON ops.load_batch (dataset, batch_id DESC);

CREATE TABLE IF NOT EXISTS ops.watermark (
    dataset     text PRIMARY KEY,
    loaded_until timestamptz NOT NULL,
    batch_id    bigint NOT NULL REFERENCES ops.load_batch
);

CREATE TABLE IF NOT EXISTS ops.loaded_file (
    dataset     text NOT NULL,
    file_name   text NOT NULL,
    sha256      text NOT NULL,
    batch_id    bigint NOT NULL REFERENCES ops.load_batch,
    PRIMARY KEY (dataset, file_name)
);

CREATE TABLE IF NOT EXISTS ops.rejected_record (
    dataset      text NOT NULL,
    record_hash  text NOT NULL,
    batch_id     bigint NOT NULL REFERENCES ops.load_batch,
    reference    text NOT NULL,
    reasons      text[] NOT NULL,
    payload      jsonb NOT NULL,
    PRIMARY KEY (dataset, reference, record_hash)
);

CREATE TABLE IF NOT EXISTS ops.reconciliation (
    run_id           text NOT NULL,
    dataset          text NOT NULL,
    measure          text NOT NULL,
    cutoff           timestamptz NOT NULL,
    source_value     numeric NOT NULL,
    warehouse_value  numeric NOT NULL,
    checked_at       timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (run_id, dataset, measure)
);
