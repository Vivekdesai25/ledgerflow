"""Seven deliveries in a fresh synthetic scope. Uses the same runner as the CLI."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from generators.fixture import generate
from ingestion.database import session
from ingestion.runner import Interrupted, run


def fail_at(point):
    if point == "before_watermark":
        raise Interrupted()


def demo(db, folder):
    _, events = generate()
    path = Path(folder) / "gateway.json"

    def deliver(mode, rows, inject=None):
        path.write_text(json.dumps(rows))
        return run(db, "gateway", "demo", mode, path, inject=inject)

    first = deliver("full", events[:2])
    yield first
    yield run(db, None, None, "replay", batch_id=first["batch_id"])
    yield deliver("incremental", events[2:4])
    yield deliver("incremental", [dict(events[0], amount=1), dict(events[1], amount=-1)])
    try:
        deliver("incremental", events[4:6], fail_at)
    except Interrupted:
        failed = db.query("SELECT to_jsonb(r) FROM ingestion.runs r ORDER BY run_id DESC LIMIT 1")[0]
        yield failed
        yield run(db, None, None, "replay", batch_id=failed["batch_id"])
    _, history = generate(day="2026-12-31")
    yield deliver("backfill", [dict(history[0], payment_id="H1", event_id="EH1")])


if __name__ == "__main__":
    with session() as db, TemporaryDirectory() as folder:
        print("run read accepted duplicate rejected rollback old new status | current paise")
        for row in demo(db, folder):
            totals = db.query("""SELECT json_build_array(count(*),sum((payload->>'amount')::bigint))
                FROM ingestion.current_records WHERE scope='demo' AND source='gateway'""")[0]
            print(*(row[key] for key in ("run_id", "records_read", "accepted", "duplicates",
                  "rejected", "rolled_back", "previous_mark", "new_mark", "status")), "|", *totals)
