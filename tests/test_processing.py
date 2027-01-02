import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from processing.export import digest, encoded, land, write_once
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

    def test_second_writer_blocked(self):
        with writer(self.root), self.assertRaises(BlockingIOError), writer(self.root):
            self.fail("concurrent lock")
