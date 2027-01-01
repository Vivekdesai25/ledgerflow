# M03 · Ingestion and recovery
[Run the lab](learning/commands-cheatsheet.md) · [Contracts](../config/sources.toml) · [Migration](../sql/migrations/002_ingestion.sql) · [Inspection SQL](../sql/ingestion/inspect.sql)

## What runs
Python 3.12 reads a supplied delivery or extracts payment changes. A single psql session runs through Docker inside the selected LedgerFlow PostgreSQL 16 container. This keeps transaction and lock ownership together without another driver or exposed port. It costs several SQL round trips per row. Use small trusted synthetic files. This is a command-line loader, with no directory watcher, scheduler or external connections.

Apply 001, seed the source and apply 002 once in a fresh dedicated ledgerflow_m03 database. The [test script](../scripts/check_postgres.sh) does this automatically. It sets LEDGERFLOW_CONTAINER to the full Docker ID. The demo and lab use temporary storage. History survives worker restarts within that database and disappears when the container is removed. For longer retention the database would need persistent storage. Never point these tests at a shared database.

## Identity and incremental rules
| Stream | Identity and evidence | Cursor |
|---|---|---|
| gateway | JSON array of captures, event_id and payment_id | File ledger per scope |
| bank | CSV header and rows, bank_id and settlement_id | File ledger per scope |
| payments | Versioned source.payments images, change_id and payment_id | Highest committed change_id |

- Specify a stable producer namespace with --scope. Independent fixed fixtures that reuse P1 need distinct scopes such as fixed-20270101 and fixed-20270102. Retain the original scope for late rows, corrections, renamed files and retries. For independent same-day samples include a stable dataset identifier. Changing scope for a retry defeats deduplication.
- File identity combines source, scope, schema version and SHA-256 of the exact bytes. A renamed copy skips. Changed bytes under the same name form another batch. The file mark is the highest normal batch ID processed, with possible gaps. The checksum ledger determines membership. No event-date filter drops a late delivery. Missing files must be supplied explicitly.
- Full processes the supplied file or all payment changes. Incremental accepts another file or selects changes above the cursor. Neither truncates data. Backfill reads a historical file or payment changes from the start through an optional inclusive ID. It leaves the cursor unchanged. Replay uses saved batch bytes. A previously committed file is skipped, even if it contained rejects. Submit corrected bytes in the same scope for revalidation.
- Immutable files use version zero. Compare normalized facts excluding the transport event ID. An alias with identical facts is a duplicate. A reused ID with incompatible facts is quarantined. Conflicting accepted financial values require investigation, with no automatic overwrite. Versions are supported for PostgreSQL inserts and updates only.
- Migration 002 snapshots existing payments under a table lock. A trigger serializes changes using a transaction advisory lock before allocating IDs. This avoids a higher ID becoming visible while a lower ID is still pending. A single ordered SELECT fixes the visible upper boundary. Changes committed later appear next time. No delete capture, key changes, cross-database replication or other source tables. A trigger-disabled interval needs explicit reconciliation.

## Durability and audit
The runner takes a nonblocking session advisory lock for all streams. This deliberately favors simple recovery over parallelism. A second worker exits busy. The next lock holder marks abandoned RUNNING attempts INTERRUPTED. Failures before the loader can read input or reach its database have no registered batch.

| Relation | Grain and use |
|---|---|
| payment_changes | One trigger image or initial snapshot per change ID |
| batches | One scoped delivery with original bytes, checksum and receipt time |
| runs | One attempt per batch and attempt number, with filename, mode, status, timestamps, counts and marks |
| records | One classified row per processed run and 1-based logical ordinal. Reject reason and source reference lead back to original bytes. |
| watermarks | One normal cursor per source and scope with last advancing run |
| current_records (view) | Latest accepted version per scoped business ID. Sum this view within one stream to avoid counting updates twice. |

Registration and read counts commit before the work transaction. For a parsed input, read = accepted + duplicates + rejected + rolled_back. During processing rolled_back reserves the uncommitted input count. A failed attempt has no committed classifications. Empty inputs skip. An identical committed delivery counts all rows as suppressed duplicates without creating new detail rows. Original rejects remain visible.

The work transaction includes outcomes, cursor update and success status. Rejectable rows allow advancement because raw evidence and reason are saved together. Invalid headers, malformed JSON and ambiguous JSON keys fail the batch. Session loss rolls back unfinished SQL. Inspect audit before retrying after an uncertain response. Retrying a committed attempt skips it. This provides idempotent writes under at-least-once delivery within the same database.

## Measured demonstration
Run `./scripts/check_postgres.sh` from the repository root. [Demo](../ingestion/demo.py) uses generated gateway events. [Integration assertions](../tests/ingestion_postgres.py) verify the following fresh-database results. The last column is cumulative accepted capture value in paise.

| Run | Read | Accepted | Duplicate | Rejected | Rolled back | Mark | Outcome | Paise |
|---|---:|---:|---:|---:|---:|---|---|---:|
| 1 Full | 2 | 2 | 0 | 0 | 0 | 0→1 | SUCCEEDED | 120000 |
| 2 Replay | 2 | 0 | 2 | 0 | 0 | 1→1 | SKIPPED | 120000 |
| 3 Incremental | 2 | 1 | 1 | 0 | 0 | 1→2 | SUCCEEDED | 150000 |
| 4 Conflict and negative amount | 2 | 0 | 0 | 2 | 0 | 2→3 | SUCCEEDED | 150000 |
| 5 Interrupted | 2 | 0 | 0 | 0 | 2 | 3→3 | INTERRUPTED | 150000 |
| 6 Recovery | 2 | 2 | 0 | 0 | 0 | 3→4 | SUCCEEDED | 240000 |
| 7 Backfill | 1 | 1 | 0 | 0 | 0 | 4→4 | SUCCEEDED | 340000 |

Six distinct captures total ₹3,400. This is a subset with an added historical capture, separate from the M02 nine-order example.
