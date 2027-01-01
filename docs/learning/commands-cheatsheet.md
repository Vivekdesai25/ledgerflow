# Commands from the LedgerFlow root
Use Python 3.12 in Bash. The generator prints exports to standard output without saving datasets.

```bash
python3 -m compileall -q -f generators tests
python3 -B -m unittest discover -s tests -v
python3 -B -m unittest discover -s tests -k deadline
python3 -B -m generators.fixture bank
python3 -B -m generators.fixture gateway
python3 -B -m generators.fixture settlements
python3 -B -m generators.fixture seed
```

The first two commands reproduce the [CI steps](../../.github/workflows/checks.yml). compileall forces a quiet syntax check including scripts outside test discovery and writes ignored bytecode caches. unittest discovers tests under tests, -v prints each result and -B suppresses new bytecode during testing. The -k filter runs matching names only. The workflow runs on pushes to main, manual requests and relevant pull requests, uses read-only repository access and installs no project packages.

M02 now has 21 tests, including one matching deadline. Expect six bank CSV rows plus a header, nine JSON deliveries, seven settlement headers with eight items, and a PostgreSQL COPY script. Printing the script leaves databases untouched.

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
