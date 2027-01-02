"""Single-writer state, independent of M03 ingestion watermarks."""
import fcntl
import json
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from processing.export import digest, encoded, read_verified, write_once


@contextmanager
def writer(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".writer").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def pending(root):
    """Resume one unfinished group first, even if new evidence has arrived."""
    done = set()
    for path in sorted((root / "metadata").glob("*/inputs.json")):
        group = path.parent
        keys = json.loads(path.read_text())
        if not (group / "complete.json").exists():
            return group, keys
        done.update(keys)
    keys = sorted(p.stem for p in (root / "inputs").glob("*.json") if p.stem not in done)
    if not keys:
        return None
    verified_paths(root, keys)  # Never freeze a new group containing unverified inputs.
    group = root / "metadata" / digest(encoded(keys))
    write_once(group / "inputs.json", encoded(keys))
    return group, keys


def verified_paths(root, keys):
    """Check each pending run against its retained evidence, including on retry."""
    paths = []
    for key in keys:
        path = root / "inputs" / f"{key}.json"
        rows = json.loads(read_verified(root, key))
        if not rows or len(rows) != rows[0]["records_read"]:
            raise ValueError(f"incomplete run: {key}")
        checksum = rows[0]["checksum"]
        evidence = f"evidence/{checksum}.bin"
        for number, row in enumerate(rows, 1):
            if (row["input_id"] != key or row["row_no"] != number
                    or row["checksum"] != checksum or row["evidence"] != evidence
                    or row["record_id"] != digest(encoded([key, number]))):
                raise ValueError(f"invalid lineage: {key}")
        if digest((root / evidence).read_bytes()) != checksum:
            raise ValueError(f"damaged evidence: {key}")
        paths.append(str(path))
    return paths


def publish(df, path, compression):
    """Atomic local directory rename after Spark completes the write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent, prefix=".stage-") as tmp:
        staged = Path(tmp) / "rows"
        df.coalesce(1).write.option("compression", compression).parquet(str(staged))
        os.rename(staged, path)
