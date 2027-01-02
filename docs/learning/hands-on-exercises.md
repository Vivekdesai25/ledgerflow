# Eleven exercises
Use the [command guide](commands-cheatsheet.md) from the repository root. Predict each result before running it. All changes below stay in memory.

## M01 · Foundation and requirements

### A. Check repository boundaries
Run `git rev-parse --show-toplevel` and `git check-ignore .env data/example.csv`. Confirm the root ends in projects/ledgerflow and both paths are ignored. No file creation is needed. Explain why a generated dataset should stay outside the change history.

### B. Write an acceptance example
Using the [business rules](../business.md), calculate the fee, expected credit and shortfall for a ₹1,000 capture at 230 basis points with no refund and a ₹900 deposit. Write one sentence explaining the discrepancy without guessing its cause. Check your numbers against ₹23, ₹977 and ₹77.

### C. Review the architecture
Sketch two paths from the [implemented diagram](architecture-explained.md). Mark where E4 can be inspected and where a second bank row for S8 is rejected. Compare with the [target](../architecture.md) and name one planned step. Expected answers are Python gateway checks, PostgreSQL uniqueness and, for example, scheduled ingestion.

## M02 · Source implementation

### 1. Find a shared deposit
Run the default settlements and bank exports. Which payment IDs share S8? Look for P8 and P9 and one B8 deposit of 146,550 paise. Explain why adding the deposit once per item doubles the total.

### 2. Move the cutoff
```bash
python3 -B - <<'PY'
from datetime import datetime
from generators.fixture import generate
from generators.checks import inspect_snapshot

tables, events = generate()
for clock in ("06:07", "06:08", "07:00"):
    cutoff = datetime.fromisoformat(f"2027-01-02T{clock}:00Z")
    print(clock, inspect_snapshot(tables, events, cutoff)["cash"]["S7"])
PY
```

Expect pending, missing, then late with zero shortfall. Change the last time to 06:59 and explain why the bank row is still invisible.

### 3. Find missing settlement items
```bash
python3 -B - <<'PY'
import tomllib
from pathlib import Path
from generators.sample import Settings, sample

settings = Settings(**tomllib.loads(Path("config/sample.toml").read_text()))
tables, events = sample(settings, 42)
paid = {row["payment_id"] for row in events}
allocated = {row["payment_id"] for row in tables["settlement_items"]}
print(len(paid), len(allocated), sorted(paid - allocated))
PY
```

Expect `33 31 ['P27', 'P3']`. Sets collapse repeated deliveries. Explain why this proves allocation coverage for the generated IDs but cannot detect conflicting payloads. Compare the [debugging notes](debugging-notes.md).

## M03 · Replay and recovery

### 1. Compare a file with its replay
In the [fresh lab](commands-cheatsheet.md) run the first two gateway commands and audit. Compare batch_id, run_id and attempt. Expect one batch, two runs, attempts 1 and 2, and no additional accepted captures. Explain why changing the scope would break the experiment.

### 2. Recover and backfill
Run `./scripts/check_postgres.sh` outside the lab. Cover the last three lines of the demo table and predict their totals. The interruption leaves 150,000 paise, recovery raises it to 240,000 and backfill reaches 340,000. Explain why the last two marks both equal 4 using the [transaction diagram](../architecture.md).

## M04 · Three lab exercises
1. Run the [export-only command](commands-cheatsheet.md). Inspect the first input's evidence reference and compare its checksum with sha256sum of the referenced file. Explain why hashing the parsed JSON could differ.
2. With the Spark runtime available, inspect the projection plan from the [integration suite](../../tests/lakehouse_integration.py). Find ReadSchema and PushedFilters. Predict which columns are unnecessary for a source-only filtered count.
3. Use the [history queries](important-sql-queries.md) to compare the first nonempty payment snapshot with the current one. Predict the effect of a 100-paise correction and a 1,500-paise late insert. Check that the gateway demo balance is unchanged.

## M05 · Predict before querying
1. Use the [inspection command](commands-cheatsheet.md) and replace the selection with S5. Explain why adding fee and shortfall would double count. Expected answer is 100 paise confirmed and zero unexplained.
2. Join settlement_reconciliation to reconciliation_runs by run_id. Filter S7 and order by as_of. Find pending, overdue and two matched rows with late=1 across four snapshots.
3. In a temporary copy of the [unit fixture test](../../tests/test_reconciliation.py), change the first credit to 97,801 paise. Predict −101 unexplained. Compare that overpayment to the unknown difference for S3.
