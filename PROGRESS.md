# Milestones and handover
Budget in hours. Each milestone includes tests and learning notes. P0 covers the working path, P1 adds investigation and research depth, P2 cloud and browser SQL experiments wait for spare time.

| Milestone | Hours | Priority | State | Acceptance |
|---|---:|---|---|---|
| M01 Foundation | 3 | P0 | Verified locally | Independent main, rules, architecture, backlog and contribution checks |
| M02 Sources | 5 | P0 | Verified locally | Recreate PostgreSQL, load and verify seeded cases, configure scale and rates |
| M03 Ingestion | 6 | P0 | Merged · PR #2 | Replay a batch without duplicates, audit files and advance watermarks safely |
| M04 Spark and Delta | 7 | P0 | Merged · PR #4 | Validate Bronze to Silver, quarantine invalid rows, prove merge and history |
| M05 Reconciliation | 8 | P0 | Verified locally · issue #5 | Match groups, historical rates, late corrections and ambiguous records against truth |
| M06 Warehouse | 6 | P0 | Planned | dbt-duckdb facts and dimensions tie to source totals |
| M07 Airflow | 5 | P0 | Planned | Run DAG and restart a failed task safely |
| M08 Reliability | 5 | P0 | Planned | Detect drift, inspect rejects and recover a backfill |
| M09 Experiments | 5 | P1 | Planned | Measure reproducible failure and performance comparisons |
| M10 Explorer | 10 | P0 | Planned | Trace money and freshness from static exports, add P1 simulations |
| M11 Delivery | 5 | P0 | Planned | Verify Actions and authorized zero-cost site with laptop off |
| M12 Handover | 5 | P0 | Planned | Reproduce from clean setup, review limitations, learning guide and release |

## Handover · 2027-01-02
- Foundation and source work integrated on main. [Learning guide](docs/learning/README.md) covers M01–M05 and is part of milestone completion.
- M02 checkpoint passed 21 Python tests and repeatability checks for four CLI formats in both modes. PostgreSQL 16.16 recreated 11 tables in each of two fresh databases. Seven default batches matched independent expectations, including missing S3 and grouped S8. Seven invalid writes rejected. [Walkthrough](docs/learning/concepts.md).
- Config seed 42 produced 40 orders, 33 captures, 31 batches and 26 credits totaling 5,972,950 paise. Sample integration checked counts and bank total. Only the default fixture has a full independent batch oracle. No live services required. Check GitHub Actions separately for hosted results.
- [M01–M02 checkpoint](docs/m01-m02.md) verified local CI commands, both export modes, schema counts and teaching examples. M03 merged at 6b97e5b through PR #2. Post-merge CI passed and issue #1 closed.
- [M03 verification](docs/ingestion.md) passed 25 Python tests, 11 PostgreSQL ingestion tests and the M02 SQL suite. Seven deliveries ended at six current captures totaling 340,000 paise. The reviewed fix is part of main.
- PR #2 cleanup review · three consecutive demonstrations exited 0 with zero containers remaining. [Failure simulations and fix](docs/learning/debugging-notes.md).
- M04 issue #3 · 33 lightweight tests and 11 M03 PostgreSQL integration tests passed. The demo exported seven initial runs and two later runs. Both repeat exports added zero. [Lakehouse guide](docs/lakehouse.md). Local Spark integration passed with 26 Bronze rows, 22 current Silver facts, two rejects and one duplicate. Delta v1 and v2 payment balances were 450,000 and 451,600 paise. Recovery and stale replay passed. PR #4 merged as c81fa18. Post-merge checks passed and issue #3 closed.
- M04-F01 · Reproduced a one-paise parsed edit on a copy. Verified it now blocks new and resumed processing before Silver. The full demo retained 26 Bronze rows, 22 current facts and the ₹3,400 gateway baseline. [Legacy recovery](docs/lakehouse.md#parsed-input-integrity-and-legacy-roots).
- M05 [reconciliation](docs/reconciliation.md) · 51 lightweight tests and 11 PostgreSQL integration tests passed. The shared Spark lab verified four published runs, late resolution, P10’s missing rate and replay without drift. Await review before M06.
- PR #6 review · Reproduced M05-F01 and M05-F02 at cc91dd3. [Publication freshness and zero-net handling](docs/reconciliation.md#current-and-historical-results) passed 61 lightweight tests including 10 new cases, 11 PostgreSQL integration checks and the complete Spark demo. The ₹4,271.50 operational net and separate ₹3,400 gateway baseline held. Temporary PostgreSQL removed.
