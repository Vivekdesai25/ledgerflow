"""Single-writer state, independent of M03 ingestion watermarks."""
import fcntl
import json
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from processing.export import digest, encoded, write_once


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
    group = root / "metadata" / digest(encoded(keys))
    write_once(group / "inputs.json", encoded(keys))
    return group, keys


def publish(df, path, compression):
    """Atomic local directory rename after Spark completes the write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent, prefix=".stage-") as tmp:
        staged = Path(tmp) / "rows"
        df.coalesce(1).write.option("compression", compression).parquet(str(staged))
        os.rename(staged, path)
