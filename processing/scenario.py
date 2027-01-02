"""Prepare two M03 deliveries in the disposable demo DB before starting Spark."""
import csv
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from generators.fixture import generate
from ingestion.database import session
from ingestion.runner import run
from processing.export import export
from reconciliation.inputs import snapshot
from processing.state import pending, writer


def prepare(root, folder):
    if (root / "inputs").exists():
        raise ValueError("demo requires a fresh directory")
    bank = folder / "bank.csv"
    rows = generate()[0]["bank_transactions"]
    with bank.open("w", newline="") as stream:
        out = csv.DictWriter(stream, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)
    with session() as db:
        run(db, "bank", "demo", "full", bank)
        run(db, "payments", "source.payments", "full")
        snapshot(db, root, "initial")
    assert export(root, "lab") == 7
    assert export(root, "lab") == 0
    first, keys = pending(root)  # Freeze the initial inputs before late changes arrive.
    assert len(keys) == 7
    print("Initial committed runs", len(keys), "re-export added 0")

    with session() as db:
        # Correct the order and payment together. Keep event time unchanged.
        db.query("""BEGIN;
            UPDATE source.orders SET amount=100100 WHERE order_id='O1';
            UPDATE source.payments SET amount=100100 WHERE payment_id='P1';
            INSERT INTO source.orders VALUES ('O10','C1','M1',1500,'2026-12-01 05:00Z');
            INSERT INTO source.payment_attempts VALUES
                ('A10','O10','G1','captured','2026-12-01 05:01Z');
            INSERT INTO source.payments VALUES ('P10','A10','R1',1500,'2026-12-01 05:02Z');
            COMMIT""")
        run(db, "payments", "source.payments", "incremental")
        snapshot(db, root, "corrected")
        old = folder / "historic.json"
        old.write_text(json.dumps(generate(day="2026-12-01")[1][:1]))
        run(db, "gateway", "history", "backfill", old)
        before = db.query("SELECT to_jsonb(w) FROM ingestion.watermarks w ORDER BY source,scope")
        assert export(root, "lab") == 2
        assert export(root, "lab") == 0
        assert before == db.query("SELECT to_jsonb(w) FROM ingestion.watermarks w ORDER BY source,scope")
    assert pending(root)[0] == first
    print("Additional committed runs 2, re-export added 0, watermarks unchanged")


if __name__ == "__main__":
    destination = Path(sys.argv[1]).resolve()
    with writer(destination), TemporaryDirectory() as temp:
        prepare(destination, Path(temp))
