import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from generators.fixture import generate
from ingestion.validation import config, normalize, parse


class ContractTests(unittest.TestCase):
    def test_record_reasons(self):
        row = generate()[1][0]
        gateway = config("gateway")
        for invalid, code in [
            ([], "shape"), ({}, "missing_column"), (dict(row, event_id=""), "identifier"),
            (dict(row, status="paid"), "status"), (dict(row, schema_version=2), "schema_version"),
            (dict(row, occurred_at="2027-01-01"), "timestamp"),
            (dict(row, occurred_at="invalid"), "timestamp"),
        ]:
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, code):
                normalize(invalid, gateway)

    def test_money_never_coerced(self):
        gateway = config("gateway")
        for amount in [True, "3", 1.25, -1, 0, 2**63]:
            raw = json.dumps([dict(generate()[1][0], amount=amount)]).encode()
            with self.assertRaisesRegex(ValueError, "amount"):
                normalize(parse(raw, gateway)[0], gateway)

    def test_schema_blocks_ambiguous_inputs(self):
        for raw in [b'{}', b'[{"amount":1,"amount":2}]', b'bad']:
            with self.assertRaises(ValueError):
                parse(raw, config("gateway"))
        with self.assertRaises(ValueError):
            parse(b"bank_id,amount\n", config("bank"))

    def test_invalid_configuration(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "wrong.toml"
            path.write_text(Path("config/sources.toml").read_text().replace("checksum", "clock"))
            with self.assertRaises(ValueError):
                config("gateway", path)
