import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from processing.export import digest, encoded, input_digest, land, write_once
from processing.state import pending, verified_paths, writer


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.raw = b'[  {"amount": 123}  ]\n'
        self.run = dict(run_id=9, evidence_hex=self.raw.hex(), checksum=digest(self.raw),
                        records_read=1, rows=[dict(row_no=1, payload='{"amount": 123}')])

    def test_exact_evidence_and_immutable_replay(self):
        key = land(self.root, 'a', self.run)
        self.assertEqual(land(self.root, 'a', self.run), key)
        row = json.loads((self.root / 'inputs' / f'{key}.json').read_text())[0]
        self.assertEqual((self.root / row['evidence']).read_bytes(), self.raw)
        self.assertNotEqual(row['payload'].encode(), self.raw)
        self.assertNotEqual(land(self.root, 'b', self.run), key)
        with self.assertRaisesRegex(ValueError, 'immutable'):
            land(self.root, 'a', dict(self.run, attempt=2))

    def test_bad_input_never_enqueued(self):
        for bad in (dict(checksum='bad'), dict(records_read=2)):
            with self.assertRaises(ValueError):
                land(self.root, 'a', dict(self.run, **bad))
        self.assertIsNone(pending(self.root))

    def test_late_lower_id_waits_for_unfinished_group(self):
        first = land(self.root, 'a', self.run)
        group, keys = pending(self.root)
        late = land(self.root, 'a', dict(self.run, run_id=3))
        self.assertEqual(pending(self.root), (group, [first]))
        write_once(group / 'complete.json', encoded({}))
        self.assertEqual(pending(self.root)[1], [late])

    def test_pending_evidence_damage_stops_retry(self):
        key = land(self.root, "lab", self.run)
        work = pending(self.root)
        self.assertEqual(len(verified_paths(self.root, [key])), 1)
        evidence = self.root / "evidence" / f"{digest(self.raw)}.bin"
        evidence.write_bytes(b"truncated")
        with self.assertRaisesRegex(ValueError, "damaged evidence"):
            verified_paths(self.root, [key])
        self.assertEqual(pending(self.root), work)
        evidence.write_bytes(self.raw)
        self.assertEqual(len(verified_paths(self.root, [key])), 1)

    def test_exact_serialization_checked_before_discovery(self):
        self.run.update(source="gateway")
        self.run["rows"][0]["payload"] = '{"amount": 30000, "status": "captured"}'
        key = land(self.root, "lab", self.run)
        path = self.root / "inputs" / f"{key}.json"
        trusted = path.read_bytes()
        self.assertEqual(input_digest(self.root, key).read_text(), digest(trusted))
        for before, after in [(b"30000", b"30001"), (b"captured", b"refunded"),
                              (b"gateway", b"changed"), (b"30000", b"30000 ")]:
            with self.subTest(before=before, after=after):
                path.write_bytes(trusted.replace(before, after))
                with self.assertRaisesRegex(ValueError, "digest mismatch"):
                    pending(self.root)
                self.assertFalse((self.root / "metadata").exists())
        path.write_bytes(trusted)
        self.assertEqual(pending(self.root)[1], [key])

    def test_missing_or_invalid_digest_cannot_be_recreated_from_input(self):
        key = land(self.root, "lab", self.run)
        manifest = input_digest(self.root, key)
        trusted = manifest.read_bytes()
        manifest.unlink()
        for call in (lambda: pending(self.root), lambda: verified_paths(self.root, [key]),
                     lambda: land(self.root, "lab", self.run)):
            with self.assertRaisesRegex(ValueError, "missing parsed input or digest"):
                call()
        self.assertFalse(manifest.exists())
        manifest.write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            verified_paths(self.root, [key])
        manifest.write_bytes(trusted)
        self.assertEqual(pending(self.root)[1], [key])

    def test_interrupted_publication_leaves_no_eligible_input(self):
        def stop_before_link(path, data):
            if path.suffix == ".json":
                raise InterruptedError()
            write_once(path, data)

        with patch("processing.export.write_once", side_effect=stop_before_link):
            with self.assertRaises(InterruptedError):
                land(self.root, "lab", self.run)
        self.assertTrue(list((self.root / "integrity").glob("*.sha256")))
        self.assertIsNone(pending(self.root))
        key = land(self.root, "lab", self.run)
        self.assertEqual(pending(self.root)[1], [key])

    def test_second_writer_blocked(self):
        with writer(self.root), self.assertRaises(BlockingIOError), writer(self.root):
            self.fail("concurrent lock")
