import io
import tomllib
import unittest
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from generators.checks import inspect_snapshot
from generators.fixture import emit_seed
from generators.sample import Settings, sample


class SampleTests(unittest.TestCase):
    def setUp(self):
        self.config = Settings(**tomllib.loads(Path("config/sample.toml").read_text()))
        self.cutoff = datetime(2027, 2, 1, tzinfo=UTC)

    def test_sample(self):
        tables, events = sample(self.config, 42)
        self.assertEqual((tables, events), sample(self.config, 42))
        self.assertEqual(len(tables["orders"]), 40)
        result = inspect_snapshot(tables, events, self.cutoff)
        self.assertEqual(result["unallocated"], ["P27", "P3"])
        self.assertEqual(result["wrong_fees"], ["P17", "P34"])
        self.assertEqual(len(result["duplicate_events"]), 6)
        for p in tables["payments"]:
            day = datetime.fromisoformat(p["captured_at"]).date()
            self.assertTrue(self.config.start <= day <= self.config.end)

    def test_extreme_rates(self):
        cfg = replace(self.config, orders=100, success=100, refund=100, partial=100,
                      duplicate=100, missing_settlement=0, missing_credit=0, delay=100,
                      wrong_fee=100, customers=50, merchants=10)
        tables, events = sample(cfg, 1)
        self.assertLessEqual(sum(map(len, tables.values())) + len(events), 1000)
        result = inspect_snapshot(tables, events, self.cutoff)
        self.assertEqual(len(result["duplicate_events"]), 100)
        self.assertEqual(len(result["wrong_fees"]), 100)
        self.assertTrue(all(row[2:] == [100, "late"] for row in result["cash"].values()))
        tables, events = sample(replace(cfg, partial=0), 1)
        result = inspect_snapshot(tables, events, self.cutoff)
        self.assertEqual(len(result["cash"]), 100)
        self.assertTrue(all(row[3] == "no_credit_due" for row in result["cash"].values()))

    def test_no_captures(self):
        tables, events = sample(replace(self.config, success=0), 42)
        self.assertEqual(inspect_snapshot(tables, events, self.cutoff)["cash"], {})
        output = io.StringIO()
        emit_seed(tables, output)
        self.assertNotIn("COPY source.payments", output.getvalue())

    def test_missing_credit(self):
        cfg = replace(self.config, success=100, missing_credit=100, missing_settlement=0, refund=0)
        result = inspect_snapshot(*sample(cfg, 7), self.cutoff)
        self.assertEqual(len(result["cash"]), 40)
        self.assertTrue(all(row[3] == "missing" for row in result["cash"].values()))

    def test_bad_settings(self):
        for changes in (dict(end=self.config.start.replace(year=2026)), dict(orders=101),
                        dict(delay=-1), dict(refund=True), dict(customers=0), dict(success=101)):
            with self.assertRaises(ValueError):
                replace(self.config, **changes)

    def test_bad_timing(self):
        tables, events = sample(self.config, 42)
        tables["settlements"][0]["due_at"] = "2027-02-01T00:00:00Z"
        with self.assertRaisesRegex(ValueError, "deadline"):
            inspect_snapshot(tables, events, self.cutoff)
