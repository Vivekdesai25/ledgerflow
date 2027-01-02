# LedgerFlow
**Financial Reconciliation & Data Reliability Lakehouse**
Every transaction accounted for.

**Under active development · M04 merged · M05 implemented on this branch**

LedgerFlow follows synthetic INR payments from checkout to bank credit. In the default example, a merchant captures ₹4,500 and receives ₹4,075.10. Fees and a partial refund explain ₹228.50 of the gap. One missing bank credit and a ₹1 fee overcharge explain the remaining ₹196.40.

**Implemented** · Python 3.12 generates deterministic payment, refund and settlement records. PostgreSQL models 11 source tables. SQL groups payments before matching deposits, and Python checks duplicates, historical rates and late credits. Docker runs isolated PostgreSQL tests.

[Incremental ingestion and recovery](docs/ingestion.md) handles gateway JSON, bank CSV and PostgreSQL payment changes. Replay the seven-run demonstration with `./scripts/check_postgres.sh` using the cached image.

[M04 Bronze Parquet and Silver Delta](docs/lakehouse.md) processes committed M03 runs with PySpark. The two-wave demonstration retains 26 Bronze rows and produces 22 current Silver facts across three tables. It exercises guarded updates, interruption recovery and Delta time travel. Use `./scripts/setup_spark.sh` once, then `./scripts/check_lakehouse.sh` for a fresh local demonstration.

[M05 reconciliation](docs/reconciliation.md) compares scoped Silver payments and credits using historical fees, successful refunds and settlement membership. Run `./scripts/check_reconciliation.sh` for the combined M04–M05 demonstration with one Spark session.

**Planned** · Airflow orchestration, dbt and DuckDB reporting, and an interactive public demo. The end-to-end lakehouse is still in development.

[M01–M02 retrospective](docs/m01-m02.md) · [Learning guide](docs/learning/README.md) · [Code walkthrough](docs/learning/code-walkthrough.md) · [SQL explained](docs/learning/important-sql-queries.md) · [Presentation notes](docs/learning/project-presentation.md)

Start with [business rules](docs/business.md), [target architecture](docs/architecture.md) and [milestones](PROGRESS.md). See [working agreements](AGENTS.md) for contribution conventions.

## Quick start
From this directory with Python 3.12, no installs required.

```bash
python3 -B -m unittest discover -s tests -v
python3 -B -m generators.fixture bank
python3 -B -m generators.fixture gateway --seed 42 --day 2027-01-01
python3 -B -m generators.fixture settlements
python3 -B -m generators.fixture seed
```

All exports go to stdout. The seed is psql input. See the [dictionary and ER diagram](docs/source.md) and [cash walkthrough](docs/learning/concepts.md).

## Optional PostgreSQL verification
Only on a **fresh, empty local development database** named ledgerflow_dev with schema creation rights. No service is required for Python tests. The migration and seed each run once and fail on conflicts. Repeat in another empty database. No reset commands are included.

```bash
set -eo pipefail
psql -X -v ON_ERROR_STOP=1 -d ledgerflow_dev -f sql/migrations/001_source.sql
python3 -B -m generators.fixture seed | psql -X -v ON_ERROR_STOP=1 -d ledgerflow_dev
psql -X -v ON_ERROR_STOP=1 -d ledgerflow_dev -f sql/analysis/batch_cash.sql
```

Expect seven batches. S3 has no credit, S5 has 100 paise excess fee, S7 is late and S8 has two captures. Check [progress](PROGRESS.md) for execution status.

## Repeatable local checks
With Docker Desktop running and postgres:16-alpine cached, run `./scripts/check_postgres.sh`. It uses three empty databases in one disposable, network-isolated container with no host mounts or published ports. It checks known cash results, constraint failures and sample totals, then stops and removes the container. The image stays cached.

For configurable data, append `--config config/sample.toml --seed 42` to any generator command above in place of `--day`. Keep the seed and configuration identical across exports. See [sample limits and assumptions](docs/source.md#configurable-mode).
