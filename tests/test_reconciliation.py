"""Independent paise expectations. No Spark, Docker or network required."""
import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from generators.fixture import generate
from reconciliation.engine import reconcile
from reconciliation.inputs import facts

FINAL = "2027-01-03T00:00Z"


class Reconciliation(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "cash.sqlite"
        self.data = generate()[0]
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row

    def apply(self, cutoff=FINAL, scope="one"):
        self.key, totals = reconcile(self.path, scope, cutoff, self.data)
        return totals

    def row(self, entity, key):
        return dict(self.db.execute(f"SELECT * FROM {entity}_reconciliation "
                                    f"WHERE run_id=? AND {entity}_id=?", (self.key, key)).fetchone())

    def flags(self):
        return sorted(r[0] for r in self.db.execute(
            "SELECT reason FROM reconciliation_exceptions WHERE run_id=?", (self.key,)))

    def test_all_batches_and_controls(self):
        t = self.apply()
        self.assertEqual((8, 450000, 12500, 10350, 427150, 407510, 19540, 100, 100, 0, 5, 3),
                         tuple(t[k] for k in "captures gross refunds fees expected received overdue "
                               "confirmed explained unexplained matched review_flags".split()))
        oracle = json.loads(Path(__file__).with_name("fixtures").joinpath("expected.json").read_text())
        for batch, values in oracle["cash"].items():
            row = self.row("settlement", batch)
            self.assertEqual(values[:3], [row[k] for k in ("expected", "actual", "difference")])
        self.assertEqual(self.row("settlement", "S8")["captures"], 2)
        self.assertEqual(self.row("settlement", "S1")["status"], "MATCHED")
        self.assertEqual(self.flags(), ["AMOUNT_MISMATCH", "FEE_MISMATCH", "LATE_CREDIT", "OVERDUE"])

    def test_duplicate_payment_credit_and_member(self):
        for name in ("payments", "bank_transactions", "settlement_items"):
            self.data[name].append(self.data[name][0].copy())
        t = self.apply()
        self.assertEqual((t["gross"], t["received"]), (450000, 407510))
        self.assertEqual(self.flags().count("DUPLICATE_EVIDENCE"), 2)

    def test_excess_fee_and_overpayment(self):
        self.data["bank_transactions"][0]["amount"] = 97800
        self.apply()
        self.assertEqual(self.row("settlement", "S1")["unexplained"], -100)
        b = self.row("settlement", "S5")
        self.assertEqual((b["difference"], b["explained"], b["unexplained"]), (100, 100, 0))

    def test_many_refunds_one_credit(self):
        for n, status in enumerate(["succeeded", "failed", "succeeded"]):
            self.data["refunds"].append(dict(self.data["refunds"][0], payment_id="P8",
                                             refund_id=str(n), status=status, amount=101))
        self.apply()
        self.assertEqual(self.row("payment", "P6")["refunded"], 12500)
        b = self.row("settlement", "S8")
        self.assertEqual((b["expected"], b["actual"], b["difference"]), (146348, 146550, -202))

    def test_invalid_and_post_settlement_refunds(self):
        r = self.data["refunds"][0]
        r["amount"] = 50001
        self.assertIsNone(self.apply()["expected"])
        self.assertIn("INVALID_REFUND", self.flags())
        self.assertIsNone(self.row("settlement", "S6")["difference"])
        r.update(amount=1, requested_at="2027-01-01T08:00Z")
        self.apply()
        self.assertIn("UNSUPPORTED_ADJUSTMENT", self.flags())

    def test_missing_and_ambiguous_membership(self):
        items = self.data["settlement_items"]
        items.pop(0)
        self.assertEqual(self.apply()["known_unassigned"], 97700)
        self.assertEqual(self.row("payment", "P1")["status"], "MISSING_SETTLEMENT")
        items.append(dict(items[0], settlement_id="S8"))
        self.assertEqual(self.apply()["captures"], 8)
        self.assertIn("INVALID_SETTLEMENT_MEMBERSHIP", self.flags())
        for batch in ("S3", "S8"):
            self.assertIsNone(self.row("settlement", batch)["expected"])

    def test_deadline_and_late_credit(self):
        for minute, status in [("06:06", "PENDING"), ("06:07", "PENDING"), ("06:08", "OVERDUE"),
                               ("07:00", "MATCHED")]:
            self.apply("2027-01-02T" + minute + "Z")
            row = self.row("settlement", "S7")
            self.assertEqual(row["status"], status)
            if status != "MATCHED":
                self.assertIsNone(row["difference"])
        self.assertTrue(row["late"])
        self.data["bank_transactions"][-2]["credited_at"] = "2027-01-02T11:37+05:30"
        self.apply()
        self.assertFalse(self.row("settlement", "S7")["late"])

    def test_temporal_boundary_and_reference(self):
        rules = self.data["merchant_fee_rules"]
        rules.append(dict(rules[0], effective_from="2027-01-01T06:03Z", rate_bps=100, rule_id="R2"))
        self.apply()
        self.assertEqual(self.row("payment", "P1")["expected_fee"], 2300)
        self.assertEqual(self.row("payment", "P3")["expected_fee"], 200)
        self.assertIn("RULE_REFERENCE_MISMATCH", self.flags())

    def test_unknown_conflicting_invalid_rates(self):
        rules = self.data["merchant_fee_rules"]
        original = rules.pop()
        for rows, reason in [([], "UNKNOWN_FEE_RULE"), ([original, dict(original, rule_id="RX")],
                            "CONFLICTING_FEE_RULE"), ([dict(original, rate_bps=-1)], "INVALID_FEE_RATE")]:
            rules[:] = rows
            self.assertIsNone(self.apply()["fees"])
            self.assertIn(reason, self.flags())
            self.assertEqual(self.row("settlement", "S1")["status"], "REQUIRES_REVIEW")

    def test_equal_orphan_and_ambiguous_deposits(self):
        bank = self.data["bank_transactions"]
        bank.append(dict(bank[0], bank_id="other", settlement_id="other", amount=19540))
        self.assertEqual(self.apply()["unallocated_cash"], 19540)
        self.assertIn("ORPHAN_BANK_CREDIT", self.flags())
        self.assertIsNone(self.row("settlement", "S3")["actual"])
        bank.append(dict(bank[0], bank_id="second"))
        self.assertEqual(self.apply()["unallocated_cash"], 214940)
        self.assertIn("AMBIGUOUS_MATCH", self.flags())
        self.assertIsNone(self.row("settlement", "S1")["difference"])

    def test_replay_versions_and_scope_isolation(self):
        before = self.apply()
        old = self.key
        self.assertEqual(before, self.apply())
        self.assertEqual(old, self.key)
        self.apply(scope="two")
        other = self.key
        self.data["payments"].insert(0, dict(self.data["payments"][0], version=2, amount=1500))
        self.data["orders"][0]["amount"] = 1500
        self.apply()
        self.assertEqual(self.row("payment", "P1")["expected_fee"], 35)
        self.assertEqual(dict(self.db.execute("SELECT * FROM current_runs")), {"one": self.key, "two": other})
        self.assertEqual(self.db.execute("SELECT count(*) FROM payment_reconciliation").fetchone()[0], 24)
        self.data["payments"][0]["source_scope"] = "two"
        with self.assertRaisesRegex(ValueError, "mixed"):
            self.apply()

    def test_failed_publication_and_retry(self):
        self.apply()
        old = self.key
        self.data["bank_transactions"].append(dict(bank_id="B3", settlement_id="S3", amount=19540,
                                                   credited_at="2027-01-02T08:00Z"))
        self.db.execute("""CREATE TRIGGER stop BEFORE INSERT ON reconciliation_control_totals
                        BEGIN SELECT raise(ABORT,'interrupted'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.apply()
        self.assertEqual(self.db.execute("SELECT run_id FROM current_runs").fetchone()[0], old)
        self.assertEqual(self.db.execute("SELECT count(*) FROM payment_reconciliation").fetchone()[0], 8)
        self.db.execute("DROP TRIGGER stop")
        self.assertEqual(self.apply()["overdue"], 0)
        self.assertNotIn("OVERDUE", self.flags())

    def test_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "offset"):
            self.apply("2027-01-01")
        self.data["payments"][0]["amount"] = 1.1
        with self.assertRaisesRegex(ValueError, "integer"):
            self.apply()
        self.data["payments"][0]["amount"] = 1
        with self.assertRaisesRegex(ValueError, "order amount"):
            self.apply()

    def test_snapshot_integrity(self):
        support = self.path.parent / "support"
        support.mkdir()
        (support / "initial.json").write_text("{}")
        (support / "initial.sha256").write_text("wrong")
        with self.assertRaisesRegex(ValueError, "snapshot changed"):
            facts(None, support.parent, "initial", 1, 1)

    def test_conflicts_and_exact_large_amount(self):
        amount = 1000000000000000050
        self.data["payments"][0]["amount"] = self.data["orders"][0]["amount"] = amount
        self.apply()
        self.assertEqual(self.row("payment", "P1")["expected_fee"], 23000000000000001)
        self.data["payments"].append(dict(self.data["payments"][0], amount=100))
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.apply()

    def test_future_membership_and_historical_replay(self):
        self.apply()
        current = self.key
        self.data["payments"].reverse()
        self.apply()
        self.assertEqual(current, self.key)
        t = self.apply("2027-01-01T06:12Z")
        self.assertEqual((t["settlements"], t["unassigned"], t["refunds"]), (0, 8, 0))
        self.assertEqual(self.db.execute("SELECT run_id FROM current_runs").fetchone()[0], current)

    def test_debit_is_unsupported_and_failed_attempt_is_excluded(self):
        self.data["refunds"][0]["amount"] = 50000
        self.data["payments"].append(dict(payment_id="P2", attempt_id="A2", amount=8000,
                                          rule_id="R1", captured_at="2027-01-01T06:02Z"))
        self.assertEqual(self.apply()["captures"], 8)
        self.assertIn("UNSUPPORTED_DEBIT", self.flags())
        self.assertIsNone(self.row("settlement", "S6")["difference"])

    def test_late_batch_and_duplicate_refund(self):
        self.data["refunds"].append(self.data["refunds"][0].copy())
        self.data["settlements"][1]["reported_at"] = "2027-01-02T07:00Z"
        self.apply("2027-01-02T06:00Z")
        self.assertEqual(self.row("payment", "P3")["status"], "MISSING_SETTLEMENT")
        self.assertEqual(self.apply()["refunds"], 12500)
        self.assertIn("DUPLICATE_EVIDENCE", self.flags())
        self.assertEqual(self.row("settlement", "S3")["status"], "OVERDUE")

    def current(self, scope="one"):
        return self.db.execute("SELECT run_id FROM current_runs WHERE scope=?", (scope,)).fetchone()[0]

    def test_unseen_stale_revision_kept_only_in_history(self):
        p = self.data["payments"][0]
        p["version"] = 2
        self.apply()
        latest = self.key
        p["version"] = 1
        self.apply()
        stale = self.key
        self.assertEqual(self.row("payment", "P1")["version"], 1)
        self.assertEqual(self.current(), latest)
        self.apply()
        self.assertEqual(self.key, stale)
        self.assertEqual(self.db.execute("SELECT count(*) FROM reconciliation_runs").fetchone()[0], 2)
        self.apply("2027-01-04T00:00Z")
        self.assertEqual(self.current(), latest)
        self.apply(scope="two")
        self.assertEqual(self.current("two"), self.key)

    def test_equal_cutoff_correction_and_backfill(self):
        p = self.data["payments"][0]
        p["version"] = 1
        self.apply()
        p.update(version=2, amount=100100)
        self.data["orders"][0]["amount"] = 100100
        self.apply()
        self.assertEqual(self.current(), self.key)
        current = self.key
        p["version"] = 3
        self.apply("2027-01-02T00:00Z")
        self.assertEqual(self.current(), current)

    def test_mixed_versions_missing_payment_and_unversioned_regression(self):
        first, second = self.data["payments"][:2]
        first["version"], second["version"] = 2, 3
        self.apply()
        current = self.key
        first["version"], second["version"] = 100, 2
        self.apply()
        self.assertEqual(self.current(), current)
        del second["version"]
        self.apply()
        self.assertEqual(self.current(), current)
        self.data["payments"].remove(second)
        self.apply()
        self.assertEqual(self.current(), current)

    def test_conflicting_equal_revision_and_incomparable_lineage(self):
        self.data["lineage"] = dict(origin="lab", payments=2, bank=3)
        self.apply()
        current = self.key
        self.data["payments"][0]["rule_id"] = "different"
        self.apply()
        self.assertEqual(self.current(), current)
        self.data["payments"][0]["rule_id"] = "R1"
        for lineage in [dict(origin="lab", payments=4, bank=2), dict(origin="lab", payments=4),
                        dict(origin="other", payments=4, bank=4)]:
            self.data["lineage"] = lineage
            self.apply()
            self.assertEqual(self.current(), current)

    def test_late_cash_advances_but_disappearing_cash_does_not(self):
        self.apply()
        bank = self.data["bank_transactions"]
        bank.append(dict(bank_id="B3", settlement_id="S3", amount=19540,
                         credited_at="2027-01-02T08:00Z"))
        self.assertEqual(self.apply()["overdue"], 0)
        current = self.key
        self.assertEqual(self.current(), current)
        bank.pop()
        self.data["payments"][0]["version"] = 3
        self.apply()
        self.assertEqual(self.current(), current)

    def zero_fixture(self, keep_credit=False):
        self.data["refunds"].append(dict(self.data["refunds"][0], refund_id="F1",
                                         payment_id="P1", amount=97700))
        if not keep_credit:
            self.data["bank_transactions"].pop(0)

    def test_zero_net_before_and_after_deadline(self):
        self.zero_fixture()
        for cutoff in ("2027-01-01T08:00Z", FINAL):
            totals = self.apply(cutoff)
            b = self.row("settlement", "S1")
            self.assertEqual((b["expected"], b["actual"], b["difference"], b["outstanding"],
                              b["status"]), (0, None, None, 0, "ZERO_NET"))
            self.assertEqual(totals["zero_net"], 1)
            self.assertFalse(self.db.execute("""SELECT 1 FROM reconciliation_exceptions
                WHERE run_id=? AND settlement_id='S1'""", (self.key,)).fetchone())
        self.assertEqual((totals["overdue"], totals["pending"], totals["matched"]), (19540, 0, 4))
        self.assertEqual(self.row("settlement", "S3")["status"], "OVERDUE")

    def test_zero_net_unexpected_cash(self):
        self.zero_fixture(keep_credit=True)
        totals = self.apply()
        b = self.row("settlement", "S1")
        self.assertEqual((b["status"], b["difference"]), ("AMOUNT_MISMATCH", -97700))
        self.assertEqual((totals["zero_net"], totals["overpayments"]), (0, 97700))

    def test_grouped_zero_and_invalid_membership(self):
        self.data["bank_transactions"].pop()
        for n, amount in [(8, 68390), (9, 78160)]:
            self.data["refunds"].append(dict(self.data["refunds"][0], refund_id=f"F{n}",
                                             payment_id=f"P{n}", amount=amount))
        self.assertEqual(self.apply()["zero_net"], 1)
        self.assertEqual(self.row("settlement", "S8")["status"], "ZERO_NET")
        self.data["settlements"][-1]["merchant_id"] = "other"
        self.assertEqual(self.apply()["zero_net"], 0)
        self.assertEqual(self.row("settlement", "S8")["status"], "REQUIRES_REVIEW")

    def test_zero_does_not_override_debit_or_fee_review(self):
        self.zero_fixture()
        self.data["refunds"][-1]["amount"] = 97701
        self.assertEqual(self.apply()["zero_net"], 0)
        self.assertIn("UNSUPPORTED_DEBIT", self.flags())
        self.assertEqual(self.row("settlement", "S1")["status"], "REQUIRES_REVIEW")
        self.data["refunds"][-1]["amount"] = 97700
        self.data["payments"][0]["rule_id"] = "wrong"
        self.assertEqual(self.apply()["zero_net"], 0)
        self.assertEqual(self.row("settlement", "S1")["status"], "REQUIRES_REVIEW")
        self.data["merchant_fee_rules"].clear()
        self.assertEqual(self.apply()["zero_net"], 0)
        self.assertIsNone(self.row("settlement", "S1")["expected"])
        self.assertEqual(self.row("settlement", "S1")["status"], "REQUIRES_REVIEW")

    def test_previous_control_schema_retains_history(self):
        self.apply()
        old = self.key
        self.db.execute("ALTER TABLE reconciliation_control_totals DROP COLUMN zero_net")
        self.data["payments"][0]["version"] = 2
        self.apply()
        counts = dict(self.db.execute("SELECT run_id, zero_net FROM reconciliation_control_totals"))
        self.assertEqual(counts, {old: None, self.key: 0})
