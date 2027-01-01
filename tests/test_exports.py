"""Exercise the public CLI including serialization and argument handling."""
import csv
import json
import subprocess
import sys
import unittest
from io import StringIO


class ExportTests(unittest.TestCase):
    def test_fixed_and_configured_exports(self):
        for options, captures, credits, total, batches, items in (
            ([], 8, 6, 407510, 7, 8),
            (["--config", "config/sample.toml"], 33, 26, 5972950, 31, 31),
        ):
            with self.subTest(options=options):
                def export(kind):
                    return subprocess.check_output(
                        [sys.executable, "-B", "-m", "generators.fixture", kind, *options],
                        text=True,
                    )

                events = json.loads(export("gateway"))
                self.assertEqual(len({e["payment_id"] for e in events}), captures)
                bank = list(csv.DictReader(StringIO(export("bank"))))
                self.assertEqual(len(bank), credits)
                self.assertEqual(sum(int(row["amount"]) for row in bank), total)
                report = json.loads(export("settlements"))
                ids = {row["settlement_id"] for row in report["settlements"]}
                self.assertEqual(len(ids), batches)
                self.assertEqual(len(report["settlement_items"]), items)
                self.assertTrue({row["settlement_id"] for row in bank} <= ids)
                seed = export("seed")
                self.assertTrue(seed.startswith("BEGIN;\n"))
                self.assertTrue(seed.endswith("COMMIT;\n"))
                self.assertEqual(seed.count("COPY source."), 11)
