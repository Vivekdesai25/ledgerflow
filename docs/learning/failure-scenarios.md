# Failure scenarios and safe recovery
These are synthetic cases. An observed discrepancy can be a valid test result. An invalid relationship can prevent evaluation entirely.

| Signal | Current behavior | Investigation and recovery |
|---|---|---|
| E4 delivered twice | [Checker](../../generators/checks.py) reports E4 once. Capture P4 counts once. | Compare payloads. A conflicting delivery raises an error. Preserve both inputs and resolve the source conflict before rerunning. |
| Refund total above capture | refund_totals raises excessive refund. | Sum succeeded rows for that payment. Correct the synthetic input and rerun [refund tests](../../tests/test_source.py). |
| Unknown raw status | The [invalid event](../../tests/fixtures/invalid_event.json) triggers invalid gateway event. | Check the status contract. Keep invalid data outside operational tables. |
| S3 absent from bank | Missing after the deadline. | Verify statement coverage and the exact reference. Never fabricate a zero deposit. |
| Second allocation of P8 | PostgreSQL rejects a unique key violation. | Inspect existing allocation before retrying. Use a fresh test database for a fresh seed. |

The [SQL negative tests](../../tests/constraints.sql) catch specific errors in nested blocks. If an invalid write succeeds, the test raises its own exception. This distinguishes expected rejection from an unrelated SQL failure.

## M03 recovery
- Bad CSV header or invalid JSON document means FAILED. Inspect the run and preserved file, then send a corrected delivery. A malformed row inside a valid array is quarantined individually.
- A crash before commit leaves the old cursor intact. Check audit, rerun the exact input or replay the batch ID. A dead session can leave RUNNING until the next lock holder marks it INTERRUPTED.
- If the response was lost after commit, inspect SUCCEEDED. Replaying the batch skips the delivery. Never reset watermarks to fix an uncertain response.
- Tests interrupt registration, row processing, staging, the pre-watermark boundary and the response after commit. See [integration tests](../../tests/ingestion_postgres.py).

## M04 · Resume one group
After Bronze publication, an unfinished manifest makes the group eligible again. After one table commits, the runner can reuse that table's marker. A crash between the commit and its marker retries the guarded MERGE. If all tables finish before the manifest, their markers let the next attempt finish accounting. Inspect [the recovery tests](../../tests/lakehouse_integration.py). Never delete a transaction log or reset an M03 watermark to repair a downstream failure.

## M04-F01 · Parsed input missing its digest or failing verification
Stop the group. Inspect the input ID and determine whether the file came from a legacy root, an interrupted publication or a later change. A digest without JSON is harmless and the same export can retry. JSON without a digest is untrusted. Restore a trusted pair or [rebuild separately](../lakehouse.md#parsed-input-integrity-and-legacy-roots). Leave the source watermark and existing Silver data alone.

## M05 · Recovery decisions
- Missing fee history leaves net unknown. Obtain reviewed historical evidence, then rerun with a corrected snapshot. Never fill it using the current rate.
- Two bank IDs for one batch leave both amounts unallocated. Investigate bank evidence before correcting references. An equal amount is insufficient.
- A write failure rolls back all result tables and the current pointer. [The rollback test](../../tests/test_reconciliation.py) interrupts the last insert, checks prior rows and retries successfully.

## M05 · Publication and zero balances
- A newer P1 cannot compensate for a stale P3. Inspect current_runs before using a returned run. Recover by supplying a complete snapshot with nondecreasing revisions and the missing supporting evidence. [Freshness policy](../reconciliation.md#current-and-historical-results).
- Before chasing a missing deposit, check the batch net. ZERO_NET requires no cash. Keep a positive credit for investigation and never manufacture a zero-value bank row.
