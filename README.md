# LedgerFlow
**Financial Reconciliation & Data Reliability Lakehouse**
Every transaction accounted for.

Follow synthetic payments from order to bank credit. The first slice models INR captures, gateway fees, refunds and grouped settlements. The lakehouse and public application are planned.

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

All exports go to stdout. The seed is psql input. See the [dictionary and ER diagram](docs/source.md) and [cash walkthrough](docs/learning/first-batch.md).

## Optional PostgreSQL verification
Only on a **fresh, empty local development database** named ledgerflow_dev with schema creation rights. No service is required for Python tests. The migration and seed each run once and fail on conflicts. Repeat in another empty database. No reset commands are included.

```bash
set -eo pipefail
psql -X -v ON_ERROR_STOP=1 -d ledgerflow_dev -f sql/migrations/001_source.sql
python3 -B -m generators.fixture seed | psql -X -v ON_ERROR_STOP=1 -d ledgerflow_dev
psql -X -v ON_ERROR_STOP=1 -d ledgerflow_dev -f sql/analysis/batch_cash.sql
```

Expect seven batches. S3 has no credit, S5 has 100 paise excess fee, S7 is late and S8 has two captures. Check [progress](PROGRESS.md) for execution status.
