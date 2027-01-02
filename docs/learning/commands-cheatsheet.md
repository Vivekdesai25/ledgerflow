# Commands from the LedgerFlow root
Use Python 3.12 in Bash. The generator prints exports to standard output without saving datasets.

```bash
python3 -m compileall -q -f generators ingestion tests
python3 -B -m unittest discover -s tests -v
python3 -B -m unittest discover -s tests -k deadline
python3 -B -m generators.fixture bank
python3 -B -m generators.fixture gateway
python3 -B -m generators.fixture settlements
python3 -B -m generators.fixture seed
```

The first two commands reproduce the [CI steps](../../.github/workflows/checks.yml). compileall forces a quiet syntax check including scripts outside test discovery and writes ignored bytecode caches. unittest discovers tests under tests, -v prints each result and -B suppresses new bytecode during testing. The -k filter runs matching names only. The workflow runs on pushes to main, manual requests and relevant pull requests, uses read-only repository access and installs no project packages.

The suite contains 21 M02 tests and four M03 contract tests, including one matching deadline. Expect six bank CSV rows plus a header, nine JSON deliveries, seven settlement headers with eight items, and a PostgreSQL COPY script. Printing the script leaves databases untouched.

## Change the sample
```bash
python3 -B -m generators.fixture settlements --config config/sample.toml --seed 42
python3 -B -m generators.fixture gateway --config config/sample.toml --seed 42
```

Use the same configuration and seed for every export. The [generator](../../generators/fixture.py) accepts either a fixed fixture day or a configuration file.

## Exercise PostgreSQL
```bash
./scripts/check_postgres.sh
```

Requires Docker and cached postgres:16-alpine. The [script](../../scripts/check_postgres.sh) starts an isolated container, checks seven default batches, verifies constraint rejections and prints `40|33|31|26|5972950` for sample orders, captures, batches, credits and credited paise. It stops and removes its container. For inspecting rows in a separate fresh database see [manual SQL steps](../../README.md#optional-postgresql-verification).

## M03 · Disposable Bash lab
The default script also runs the seven-step demo and 11 ingestion integration tests. To try the CLI yourself, start a fresh lab with `./scripts/check_postgres.sh --lab`. Wait for the nested Bash prompt, then run the commands below. Bash process substitution feeds generated data directly. The audit filename will be a file descriptor number. Real file paths also work.

```bash
python3 -B -m ingestion full gateway <(python3 -B -m generators.fixture gateway) --scope fixed-20270101
python3 -B -m ingestion replay 1
python3 -B -m ingestion incremental bank <(python3 -B -m generators.fixture bank) --scope fixed-20270101
python3 -B -m ingestion full payments
python3 -B -m ingestion incremental payments
python3 -B -m ingestion backfill payments --through 3
python3 -B -m ingestion audit
```

In order, expect eight accepted captures and one duplicate, nine skipped deliveries, six credits, eight payment versions, zero changes and three duplicates with the payment cursor still at 8. Audit shows up to 20 recent attempts. Replay takes a batch ID, not an attempt ID. Type `exit` in the nested shell to remove only the temporary lab. Do not reuse its IDs in another database.

## M04 · Separate processing environment
Run `python3 -B -m unittest discover -s tests` without Spark. To reproduce the verified PostgreSQL export alone, use a new ignored directory in Bash.

```bash
mkdir -p data
root=$(mktemp -d "$PWD/data/export-test.XXXXXX")
./scripts/check_postgres.sh --lakehouse "$root"
```

The initial and additional counts are seven and two runs. See [setup and integration commands](../lakehouse.md) for the separate Spark test and its verification status.

### Verified full run
From the project root with Docker running and the PostgreSQL image cached, run the setup script once per environment, then the demo.

```bash
./scripts/setup_spark.sh
./scripts/check_lakehouse.sh
```

The script prints the retained root, releases the PostgreSQL container before Spark starts and stops the Spark session at exit. Look for the initial gateway result (6, 340000), the 20 schema cases and the payment transition from 8 rows to 9. A fresh demo uses a new root. To check for pending work in the same root, use the process command in the [guide](../lakehouse.md).

## M05 · Local checks
`python3 -B -m unittest discover -s tests -p test_reconciliation.py` checks money and rollback without Spark. Run `./scripts/check_reconciliation.sh` once for both lakehouse and reconciliation. Set ROOT to the printed retained directory. Inspect the corrected snapshot read-only.

```bash
python3 - "$ROOT" <<'PY'
import sqlite3, sys
db = sqlite3.connect(f"file:{sys.argv[1]}/reconciliation.sqlite?mode=ro", uri=True)
for row in db.execute("""SELECT settlement_id, status, expected, actual, difference, explained, unexplained
FROM settlement_reconciliation JOIN current_runs USING (run_id)
WHERE scope='operational' ORDER BY settlement_id"""):
    print(row)
db.close()
PY
```
