import io
import json
import re
import unittest
from datetime import datetime
from pathlib import Path

from generators.checks import inspect_snapshot
from generators.fixture import emit_seed, fee, generate

FIXTURES = Path(__file__).parent / "fixtures"


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.t, self.events = generate()

    def inspect(self, cutoff="2027-01-03T00:00:00Z"):
        return inspect_snapshot(self.t, self.events, datetime.fromisoformat(cutoff))

    def test_round_half_up(self):
        self.assertEqual([fee(n, 230) for n in (499, 500, 100000)], [11, 12, 2300])
        self.assertEqual(fee(10**18 + 500, 230), 23000000000000012)
        for args in ((1.0, 230), (0, 230), (1, -1), (1, 10001)):
            with self.assertRaises(ValueError):
                fee(*args)

    def test_repeatability(self):
        self.assertEqual(generate(), (self.t, self.events))
        self.assertNotEqual(generate(seed=7), generate())
        self.assertEqual(generate(7, "2026-12-31"), generate(7, "2026-12-31"))

    def test_independent_truth(self):
        self.assertEqual(self.inspect(), json.loads((FIXTURES / "expected.json").read_text()))

    def test_counts_and_money(self):
        self.assertEqual(len(self.t["orders"]), 9)
        self.assertEqual(len(self.t["payments"]), 8)
        self.assertEqual(len(self.events), 9)
        self.assertEqual(sum(p["amount"] for p in self.t["payments"]), 450000)
        self.assertEqual(sum(b["amount"] for b in self.t["bank_transactions"]), 407510)
        self.assertEqual([a["attempt_id"] for a in self.t["payment_attempts"]
                          if a["status"] == "failed"], ["A0", "A2"])
        self.assertEqual([i["payment_id"] for i in self.t["settlement_items"]
                          if i["settlement_id"] == "S8"], ["P8", "P9"])

    def test_deadline_and_late_arrival(self):
        self.assertEqual(self.inspect("2027-01-02T06:03:00Z")["cash"]["S3"][3], "pending")
        self.assertEqual(self.inspect("2027-01-02T06:08:00Z")["cash"]["S7"][3], "missing")
        self.assertEqual(self.inspect()["cash"]["S7"][3], "late")

    def test_refund_cap(self):
        extra = dict(self.t["refunds"][0], refund_id="F7", amount=37500)
        self.t["refunds"].append(extra)
        self.assertEqual(self.inspect()["cash"]["S6"][0], -1150)
        extra["amount"] += 1
        with self.assertRaisesRegex(ValueError, "excessive"):
            self.inspect()
        extra["status"] = "failed"
        self.assertEqual(self.inspect()["cash"]["S6"][0], 36350)

    def test_invalid_raw(self):
        self.events.append(json.loads((FIXTURES / "invalid_event.json").read_text()))
        with self.assertRaisesRegex(ValueError, "invalid gateway"):
            self.inspect()

    def test_failed_attempt_cannot_collect(self):
        self.t["payments"][0]["attempt_id"] = "A2"
        with self.assertRaisesRegex(ValueError, "matching attempt"):
            self.inspect()

    def test_no_second_allocation(self):
        self.t["settlement_items"].append(self.t["settlement_items"][0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.inspect()

    def test_historical_rate(self):
        rule = dict(self.t["merchant_fee_rules"][0], rule_id="R2",
                    effective_from="2027-01-02T00:00:00+00:00", rate_bps=500)
        self.t["merchant_fee_rules"].append(rule)
        self.assertEqual(self.inspect()["cash"]["S1"][0], 97700)
        self.t["payments"][0]["rule_id"] = "R2"
        with self.assertRaisesRegex(ValueError, "historical"):
            self.inspect()

    def test_seed_matches_ddl_columns(self):
        ddl = Path("sql/migrations/001_source.sql").read_text()
        output = io.StringIO()
        emit_seed(self.t, output)
        self.assertEqual(output.getvalue().count("\\.\n"), 11)
        for name, rows in self.t.items():
            body = re.search(rf"CREATE TABLE {name} \((.*?)\);", ddl, re.S)[1]
            for column in rows[0]:
                self.assertRegex(body, rf"(?m)^\s*{column} (text|integer|bigint|timestamptz)")

    def test_conflicting_delivery(self):
        self.events.append(dict(self.events[0], occurred_at="2027-01-01T08:00:00Z"))
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.inspect()

    def test_invalid_credit(self):
        self.t["bank_transactions"][0]["amount"] = -1
        with self.assertRaisesRegex(ValueError, "invalid credit"):
            self.inspect()

    def test_wrong_party(self):
        self.t["settlements"][0]["merchant_id"] = "M2"
        with self.assertRaisesRegex(ValueError, "wrong settlement"):
            self.inspect()
