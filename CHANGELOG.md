# Changelog
## Unreleased
- M05-F01/F02 · Guard current results against stale or incomplete snapshots. Count valid zero-net batches separately and avoid false overdue alerts.
- M05 · Reconcile scoped Silver facts against PostgreSQL support snapshots. Publish historical SQL results, payment and batch exceptions, signed fee attribution and control totals.
- M04-F01 · Verify an independent SHA-256 of each parsed run before Bronze and on recovery. Preserve pre-fix roots for separate rebuilds.
- Verify incremental Silver MERGE, precision, schema enforcement, recovery and Delta time travel using the pinned local Spark runtime.
- Verify pending evidence checksums and row lineage before processing or resuming a lakehouse group.
- Add a scoped M03 evidence export, immutable local input manifest and M04 Spark/Delta processing harness.
- Poll for PostgreSQL container removal and preserve earlier test failures during cleanup.
- Add M03 scoped file and payment change ingestion, raw evidence, row quarantine, audit history, incremental cursors and recovery.
- Add a disposable CLI lab, seven-run demo and PostgreSQL integration checks in CI.
- Document the M01–M02 review, add syntax and export checks, and verify the PostgreSQL catalog.
- Organize the M01–M02 learning guide around the default cash investigation and reproducible exercises.
- Define the INR settlement contract, system boundaries and local development workflow.
- Add the initial source migration, batch query, deterministic exports and snapshot checks.
- Verify the source and batch query on disposable PostgreSQL 16.16 with negative constraint tests.
- Add configurable dates, counts, rates, timing validation and separate missing settlement and missing credit cases.
