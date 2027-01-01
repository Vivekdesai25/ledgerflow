"""Compare psql unaligned output with the independent default cash oracle."""
import csv
import json
import sys
from pathlib import Path

truth = json.loads(Path("tests/fixtures/expected.json").read_text())
expected = {}
for sid, (net, actual, difference, timing) in truth["cash"].items():
    expected[sid] = [
        "2" if sid == "S8" else "1", str(net), "100" if sid == "S5" else "0",
        "" if actual is None else str(actual),
        "" if difference is None else str(difference),
        {"missing": "", "on_time": "f", "late": "t"}[timing],
    ]

rows = list(csv.reader(sys.stdin, delimiter="|"))
if rows != [[sid, *expected[sid]] for sid in sorted(expected)]:
    raise SystemExit(f"Unexpected settlement results: {rows}")
print(f"All {len(rows)} batches matched independent expectations")
