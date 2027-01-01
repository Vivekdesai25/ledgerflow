"""Run after the seven deliveries in scripts/check_postgres.sh, never on a shared DB."""
import csv
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from generators.fixture import generate
from ingestion.database import session
from ingestion.runner import Interrupted, run


def stop(point, exception=Interrupted):
    def inject(at):
        if at == point:
            raise exception()
    return inject


class IngestionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = cls.enterClassContext(session())
        folder = cls.enterClassContext(TemporaryDirectory())
        cls.path = Path(folder) / "input.json"
        cls.event = generate()[1][0]

    def send(self, scope, events, mode="incremental", **kw):
        self.path.write_text(json.dumps(events))
        return run(self.db, "gateway", scope, mode, self.path, **kw)

    def test_demo(self):
        rows = self.db.query("""SELECT json_build_array(records_read,accepted,duplicates,
            rejected,rolled_back,previous_mark,new_mark,status)
            FROM ingestion.runs JOIN ingestion.batches USING(batch_id)
            WHERE scope='demo' ORDER BY run_id""")
        self.assertEqual(rows, [
            [2, 2, 0, 0, 0, 0, 1, "SUCCEEDED"],
            [2, 0, 2, 0, 0, 1, 1, "SKIPPED"],
            [2, 1, 1, 0, 0, 1, 2, "SUCCEEDED"],
            [2, 0, 0, 2, 0, 2, 3, "SUCCEEDED"],
            [2, 0, 0, 0, 2, 3, 3, "INTERRUPTED"],
            [2, 2, 0, 0, 0, 3, 4, "SUCCEEDED"],
            [1, 1, 0, 0, 0, 4, 4, "SUCCEEDED"],
        ])
        self.assertEqual(self.db.query("""SELECT json_build_array(count(*),
            sum((payload->>'amount')::bigint)) FROM ingestion.current_records
            WHERE scope='demo'"""), [[6, 340000]])
        self.assertEqual(self.db.query("""SELECT to_json(reason) FROM ingestion.records
            WHERE scope='demo' AND outcome='rejected' ORDER BY row_no"""), ["conflict", "amount"])

    def test_alias_conflicts_and_equal_or_older_events(self):
        self.send("ids", [self.event])
        other = dict(self.event, event_id="new", payment_id="P2")
        late = dict(other, event_id="late", payment_id="P3", occurred_at="2020-01-01T00:00:00Z")
        alias = dict(self.event, event_id="alias")
        result = self.send("ids", [self.event, alias, other, late, dict(alias, amount=9),
                                   dict(other, event_id="alias")])
        self.assertEqual((result["accepted"], result["duplicates"], result["rejected"]), (2, 2, 2))
        self.assertEqual(self.send("ids", [])["status"], "SKIPPED")

    def test_generated_days(self):
        for day in ["2027-01-01", "2027-01-02"]:
            events = generate(day=day)[1]
            self.assertEqual(self.send(day, events)["accepted"], 8)
            self.assertEqual(self.send(day, events)["duplicates"], 9)

    def test_bank_csv(self):
        path = self.path.with_suffix(".csv")
        rows = generate()[0]["bank_transactions"]
        def write(records):
            with path.open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(records)

        write(rows[:2])
        initial = run(self.db, "bank", "csv", "full", path)
        self.assertEqual(initial["accepted"], 2)
        renamed = path.with_name("renamed.csv")
        renamed.write_bytes(path.read_bytes())
        replay = run(self.db, "bank", "csv", "incremental", renamed)
        self.assertEqual((replay["batch_id"], replay["duplicates"]), (initial["batch_id"], 2))
        write([rows[1], rows[2], dict(rows[3], amount="1.25")])
        changed = run(self.db, "bank", "csv", "incremental", path)
        self.assertEqual((changed["accepted"], changed["duplicates"], changed["rejected"]), (1, 1, 1))
        self.assertGreater(changed["new_mark"], initial["new_mark"])
        write([rows[3]])
        self.assertEqual(run(self.db, "bank", "csv", "incremental", path)["accepted"], 1)
        write([])
        self.assertEqual(run(self.db, "bank", "csv", "incremental", path)["status"], "SKIPPED")
        self.assertEqual(self.db.query("""SELECT sum((payload->>'amount')::bigint)
            FROM ingestion.current_records WHERE scope='csv'"""), [sum(r["amount"] for r in rows[:4])])

    def test_file_failure(self):
        self.path.write_text("wrong,columns\n")
        with self.assertRaises(ValueError):
            run(self.db, "bank", "invalid", "full", self.path)
        self.assertEqual(self.db.query("""SELECT json_build_array(status,new_mark,error_code,
            convert_from(evidence,'UTF8')) FROM ingestion.runs JOIN ingestion.batches USING(batch_id)
            WHERE scope='invalid'"""), [["FAILED", 0, "file_schema", "wrong,columns\n"]])

    def test_boundaries(self):
        for point in ("registered", "processing", "staged", "before_watermark", "committed"):
            with self.subTest(point=point), self.assertRaises(Interrupted):
                self.send(point, [self.event], inject=stop(point))
            first = self.db.query("SELECT to_jsonb(r) FROM ingestion.runs r ORDER BY run_id DESC LIMIT 1")[0]
            committed = point == "committed"
            self.assertEqual(first["status"], "SUCCEEDED" if committed else "INTERRUPTED")
            self.assertEqual(first["new_mark"] > 0, committed)
            retry = run(self.db, None, None, "replay", batch_id=first["batch_id"])
            self.assertEqual((retry["attempt"], retry["accepted"]), (2, int(not committed)))

    def test_failed_write_and_abandoned_worker(self):
        with self.assertRaises(OSError):
            self.send("fault", [self.event], inject=stop("staged", OSError))
        self.assertEqual(self.db.query("""SELECT json_build_array(status,new_mark) FROM ingestion.runs
            ORDER BY run_id DESC LIMIT 1"""), [["FAILED", 0]])
        # A termination outside the Exception hierarchy closes the session mid-transaction.
        with self.assertRaises(SystemExit), session() as worker:
            run(worker, "gateway", "fault", "incremental", self.path,
                inject=stop("processing", SystemExit))
        retry = self.send("fault", [self.event])
        self.assertEqual((retry["attempt"], retry["accepted"]), (3, 1))
        self.assertEqual(self.db.query("""SELECT to_json(status) FROM ingestion.runs
            WHERE error_code='lost_session'"""), ["INTERRUPTED"])

    def test_database_changes(self):
        def read(mode="incremental", **kw):
            return run(self.db, "payments", "source.payments", mode, **kw)

        history = read("backfill", through=8)
        self.assertEqual((history["accepted"], history["new_mark"]), (8, 0))
        first = read("full")
        self.assertEqual((first["duplicates"], first["new_mark"]), (8, 8))
        self.assertEqual(read()["status"], "SKIPPED")
        self.db.query("""UPDATE source.payments SET captured_at='2020-01-01 00:00Z'
            WHERE payment_id IN ('P1','P3')""")
        with self.assertRaises(Interrupted):
            read(inject=stop("before_watermark"))
        delta = read()
        self.assertEqual((delta["accepted"], delta["previous_mark"], delta["new_mark"]), (2, 8, 10))
        self.assertEqual(read("backfill", through=3)["new_mark"], 10)
        self.assertEqual(self.db.query("""SELECT json_build_array(count(*),
            sum((payload->>'amount')::bigint)) FROM ingestion.current_records
            WHERE source='payments'"""), [[8, 450000]])

        self.db.query("""INSERT INTO source.orders VALUES
            ('O10','C1','M1',1500,'2027-01-01 05:00Z');
            INSERT INTO source.payment_attempts VALUES
            ('A10','O10','G1','captured','2027-01-01 05:05Z');
            INSERT INTO source.payments VALUES
            ('P10','A10','R1',1500,'2027-01-01 05:10Z')""")
        self.assertEqual(read()["accepted"], 1)
        self.assertEqual(read()["status"], "SKIPPED")

    def test_single_worker(self):
        with session() as owner:
            owner.query("SELECT to_json(pg_try_advisory_lock(31001))")
            with self.assertRaisesRegex(RuntimeError, "busy"):
                self.send("locked", [self.event])

    def test_backfill_retry(self):
        with self.assertRaises(Interrupted):
            self.send("historical", [self.event], mode="backfill", inject=stop("staged"))
        batch = self.db.query("SELECT batch_id FROM ingestion.runs ORDER BY run_id DESC LIMIT 1")[0]
        result = run(self.db, None, None, "replay", batch_id=batch)
        self.assertEqual((result["accepted"], result["new_mark"]), (1, 0))

    def test_cli(self):
        def cli(*args):
            output = subprocess.check_output([sys.executable, "-B", "-m", "ingestion", *args])
            return json.loads(output)
        self.path.write_text(json.dumps([self.event]))
        result = cli("full", "gateway", str(self.path), "--scope", "cli")
        self.assertEqual(result["accepted"], 1)
        self.assertEqual(cli("replay", str(result["batch_id"]))["status"], "SKIPPED")
        self.assertEqual(cli("audit")[0]["attempt"], 2)
        self.assertEqual(cli("incremental", "gateway", str(self.path), "--scope", "cli")["duplicates"], 1)
        self.assertEqual(cli("backfill", "gateway", str(self.path), "--scope", "cli")["new_mark"],
                         result["new_mark"])


if __name__ == "__main__":
    unittest.main()
