#!/usr/bin/env bash
# Keep this run's synthetic evidence for inspection. Never reset another run.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv-spark/bin/python ]]; then
    echo "Run scripts/setup_spark.sh after dependency approval." >&2
    exit 1
fi
mkdir -p data
root=$(mktemp -d "$PWD/data/m04.XXXXXXXX")
echo "Retained lakehouse: $root"
./scripts/check_postgres.sh --lakehouse "$root"
PYTHONPATH=. .venv-spark/bin/python -Bu tests/lakehouse_integration.py "$root"
du -sh "$root"
