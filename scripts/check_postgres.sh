#!/usr/bin/env bash
# Run from LedgerFlow. Never connect to an existing database.
set -euo pipefail
cd "$(dirname "$0")/.."
container=$(POSTGRES_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_hex(24))')" \
    docker run --pull=never --rm -d --network none --cpus 1 --memory 384m \
    --tmpfs /var/lib/postgresql/data:size=128m -e POSTGRES_PASSWORD postgres:16-alpine \
    -c listen_addresses='' -c shared_buffers=32MB)
cleanup() {
    local status=$? remaining poll
    if docker stop -t 10 "$container" >/dev/null; then
        # --rm can finish asynchronously after stop returns.
        for poll in {0..20}; do
            if ! remaining=$(docker ps -aq --filter "id=$container"); then
                echo "Could not verify removal of $container" >&2
                break
            fi
            if [[ -z "$remaining" ]]; then
                echo "Temporary container removed"
                exit "$status"
            fi
            if (( poll == 20 )); then
                echo "Timed out waiting for Docker to remove $container" >&2
                break
            fi
            sleep 0.25
        done
    else
        echo "Failed to stop temporary container $container" >&2
    fi
    # Cleanup failures must fail a passing suite without masking a test failure.
    if (( status == 0 )); then status=1; fi
    exit "$status"
}
trap cleanup EXIT
for attempt in {1..60}; do
    if docker exec "$container" sh -c 'test "$(cat /proc/1/comm)" = postgres && pg_isready -U postgres -q'; then
        break
    fi
    sleep 0.5
done
sql() {
    if [[ "${1:-}" == "-c" ]]; then
        docker exec "$container" psql -XqAt -v ON_ERROR_STOP=1 -U postgres -d "$db" "$@"
        return
    fi
    docker exec -i "$container" psql -XqAt -v ON_ERROR_STOP=1 -U postgres -d "$db" "$@"
}
db=postgres
sql -c 'SHOW server_version'
sql < sql/migrations/001_source.sql
schema=$(sql -c "SELECT count(*) FILTER (WHERE contype = 'p'),
    count(*) FILTER (WHERE contype = 'f'),
    (SELECT count(*) FROM pg_indexes WHERE schemaname = 'source')
    FROM pg_constraint WHERE connamespace = 'source'::regnamespace")
echo "Source primary keys|foreign keys|indexes: $schema"
test "$schema" = '11|14|19'
python3 -B -m generators.fixture seed | sql
sql < sql/analysis/batch_cash.sql | python3 -B tests/verify_cash.py
sql < tests/constraints.sql
echo 'Constraint rejection checks passed'
sql -c 'CREATE DATABASE sample'
db=sample
sql < sql/migrations/001_source.sql
python3 -B -m generators.fixture seed --config config/sample.toml | sql
summary=$(sql -c 'SELECT (SELECT count(*) FROM source.orders),
    (SELECT count(*) FROM source.payments), (SELECT count(*) FROM source.settlements),
    count(*), sum(amount) FROM source.bank_transactions')
echo "Sample orders|captures|batches|credits|paise: $summary"
test "$summary" = '40|33|31|26|5972950'
test "$(sql < sql/analysis/batch_cash.sql | wc -l)" -eq 31

sql -c 'CREATE DATABASE ledgerflow_m03'
db=ledgerflow_m03
sql < sql/migrations/001_source.sql
python3 -B -m generators.fixture seed | sql
sql < sql/migrations/002_ingestion.sql
export LEDGERFLOW_CONTAINER="$container"
if [[ "${1:-}" == "--lab" ]]; then
    echo "Disposable M03 lab ready. Run ingestion commands here. Exit to remove the database."
    bash --noprofile --norc
    exit
fi
python3 -B -m ingestion.demo
if [[ "${1:-}" == "--lakehouse" ]]; then
    python3 -B -m processing.scenario "$2"
    exit
fi
PYTHONPATH=. python3 -B tests/ingestion_postgres.py -v
sql < sql/ingestion/inspect.sql >/dev/null
