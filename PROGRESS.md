# Milestones and handover
Budget in hours. Each milestone includes tests and learning notes. P0 covers the working path, P1 adds investigation and research depth, P2 cloud and browser SQL experiments wait for spare time.

| Milestone | Hours | Priority | State | Acceptance |
|---|---:|---|---|---|
| M01 Foundation | 3 | P0 | Verified locally | Independent main, rules, architecture, backlog and contribution checks |
| M02 Sources | 5 | P0 | In progress | Recreate PostgreSQL, load and verify seeded cases, configure scale and rates |
| M03 Ingestion | 6 | P0 | Planned | Replay a batch without duplicates, audit files and advance watermarks safely |
| M04 Spark and Delta | 7 | P0 | Planned | Validate Bronze to Silver, quarantine invalid rows, prove merge and history |
| M05 Reconciliation | 8 | P0 | Planned | Match groups, historical rates, late corrections and ambiguous records against truth |
| M06 Warehouse | 6 | P0 | Planned | dbt-duckdb facts and dimensions tie to source totals |
| M07 Airflow | 5 | P0 | Planned | Run DAG and restart a failed task safely |
| M08 Reliability | 5 | P0 | Planned | Detect drift, inspect rejects and recover a backfill |
| M09 Experiments | 5 | P1 | Planned | Measure reproducible failure and performance comparisons |
| M10 Explorer | 10 | P0 | Planned | Trace money and freshness from static exports, add P1 simulations |
| M11 Delivery | 5 | P0 | Planned | Verify Actions and authorized zero-cost site with laptop off |
| M12 Handover | 5 | P0 | Planned | Reproduce from clean setup, review limitations, learning guide and release |

## Handover · 2027-01-01
- Foundation committed on main with repository-local identity. Source work on feature/postgres-schema. No remote.
- M02 partial. Python 3.12.3 passed 14 unittest cases. Repeated seed, gateway, bank and settlement CLI outputs matched byte for byte. Parsed TOML and checked local Markdown links. Nine orders, eight captures, seven batches, six credits. See [cash bridge](docs/learning/first-batch.md).
- Only static column checks for SQL. No local PostgreSQL binary or cached postgres image found. Approved postgres:16-alpine for isolated testing. Next run migration, COPY and batch query on an isolated empty DB, compare to hand expectations and test constraint failures. GitHub Actions has not run.
- Then add scale, date range, merchant/customer counts and configurable success, refund and anomaly rates. Current seed varies customers only. Complete cross-row and timing checks before M03. Keep audit schema and ingestion in M03.
