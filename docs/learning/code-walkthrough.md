# Trace P6 through the code
P6 is a ₹500 capture with a ₹125 refund. The gateway charges ₹11.50 on the original amount. The expected deposit is ₹363.50.

1. [generate](../../generators/fixture.py) returns table rows and raw deliveries. Defaults use seed 42 and 2027-01-01. The seed changes buyer assignment in fixed mode. [sample](../../generators/sample.py) instead uses [configured probabilities](../../config/sample.toml).
2. [inspect_snapshot](../../generators/checks.py) indexes IDs and checks relationships. Its refund_totals helper includes only successful returns. expected_cash validates the assigned historical rule for allocated payments and calls [fee](../../generators/money.py).
3. compare_credits checks bank visibility at the supplied cutoff. At 2027-01-03 UTC the S6 result is `[36350, 36350, 0, "on_time"]`. The fields are expected paise, actual paise, shortfall and timing. The cutoff assumes all other records are already available.
4. [Source tests](../../tests/test_source.py) compare results with [hand-written expectations](../../tests/fixtures/expected.json). The CLI exports data separately. It does not automatically call the snapshot checker.
5. For the SQL path, emit_seed writes COPY blocks. [verify_cash.py](../../tests/verify_cash.py) checks [batch query](../../sql/analysis/batch_cash.sql) output independently of the Python checker.

**Interview trade-off** · Indexing rows in memory makes IDs easy to follow. All rows must fit in memory. The configurable generator caps orders at 100, so this exercise establishes correctness on small cases only.

## M03 · Follow a retry
1. The [CLI](../../ingestion/__main__.py) opens one [psql session](../../ingestion/database.py) in the selected test container. The [runner](../../ingestion/runner.py) acquires a session lock, recovers orphan attempts and loads the [contract](../../config/sources.toml).
2. process reads a file, extracts ordered changes or retrieves saved bytes. register looks up the scoped checksum and starts a numbered attempt. Filename changes do not alter the checksum.
3. apply_batch parses rows and starts a transaction. classify uses [normalization](../../ingestion/validation.py), compares payloads and records outcomes. Partial unique indexes protect accepted event and business versions.
4. Run 5 of the [demo](../../ingestion/demo.py) raises an interruption before the watermark write. Run 6 uses the same batch ID and a new attempt. Check the [expected counters](../../tests/ingestion_postgres.py).

## M04 · Follow a correction
[Export](../../processing/export.py) checks the batch hash and saves each run separately. [State](../../processing/state.py) freezes pending keys. The [Spark session](../../processing/spark_session.py) uses two local workers, a 1 GiB heap, UTC, four shuffle partitions and no UI.

[Quality](../../processing/quality.py) builds a DataFrame plan lazily. Selecting columns and adding validation expressions describe transformations. Actions such as count and writes trigger execution. A window groups related rows by scoped business ID and sorts valid versions newest first. Moving rows between workers to do this is a shuffle. A partition is a chunk of work. The [runner](../../processing/runner.py) coalesces tiny output groups to one Parquet file and guards each payment MERGE with a strict version comparison.

## M05 · Trace a correction
[Read Silver](../../reconciliation/inputs.py) at the chosen Delta version. Check the supporting snapshot digest and payment and credit projections. [Normalize and reconcile](../../reconciliation/engine.py) within one scope. Follow P1 through [fee ranking](../../sql/reconciliation/01_payments.sql), then inspect S1 with the [current-run query](important-sql-queries.md#m05--inspect-one-run). Compare historical S1 by joining reconciliation_runs instead. Filter by scope and cutoff, then inspect the payment version in inputs. Earlier results remain unchanged.
