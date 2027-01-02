"""Bulk export one consistent M03 snapshot. No Spark dependency or cursor writes."""
import hashlib
import json
import os
import tempfile
from pathlib import Path

from ingestion.database import session


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_once(path, data):
    """Publish complete files only. Refuse a changed input with the same identity."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.link(tmp, path)
    except FileExistsError:
        if path.read_bytes() != data:
            raise ValueError(f"immutable input changed: {path.name}")
    finally:
        tmp.unlink()


def encoded(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def input_digest(root, key):
    return root / "integrity" / f"{key}.sha256"


def read_verified(root, key):
    """Compare exact bytes before parsing. Never bootstrap trust from a local copy."""
    try:
        expected = input_digest(root, key).read_bytes()
        data = (root / "inputs" / f"{key}.json").read_bytes()
    except FileNotFoundError as exc:
        raise ValueError(f"missing parsed input or digest for {key}; restore trusted files "
                         "or re-export to a fresh root") from exc
    if digest(data).encode() != expected:
        raise ValueError(f"parsed input digest mismatch for {key}; restore trusted files "
                         "or re-export to a fresh root")
    return data


def land(root, origin, delivery):
    """Keep byte-exact batch evidence separate from M03's parsed JSONB records."""
    raw = bytes.fromhex(delivery["evidence_hex"])
    checksum = digest(raw)
    if checksum != delivery["checksum"]:
        raise ValueError("source checksum mismatch")
    rows = delivery["rows"]
    if len(rows) != delivery["records_read"]:
        raise ValueError("incomplete committed run")
    key = digest(encoded([origin, delivery["run_id"]]))
    evidence = f"evidence/{checksum}.bin"
    write_once(root / evidence, raw)
    meta = {k: v for k, v in delivery.items() if k not in ("rows", "evidence_hex")}
    meta.update(origin=origin, input_id=key, evidence=evidence)
    records = []
    for row in rows:
        rid = digest(encoded([key, row["row_no"]]))
        records.append(dict(meta, **row, record_id=rid))
    data = encoded(records)
    path = root / "inputs" / f"{key}.json"
    if path.exists():
        read_verified(root, key)
    # Only the final JSON link is discoverable by pending(). A digest alone is inert.
    write_once(input_digest(root, key), digest(data).encode())
    write_once(path, data)
    return key


SNAPSHOT = """
SELECT json_build_object(
    'run_id', r.run_id, 'batch_id', b.batch_id, 'attempt', r.attempt,
    'mode', r.mode, 'filename', r.filename, 'source', b.source, 'scope', b.scope,
    'schema_version', b.schema_version, 'checksum', b.checksum,
    'received_at', b.received_at, 'committed_at', r.finished_at,
    'evidence_hex', encode(b.evidence,'hex'), 'records_read', r.records_read,
    'rows', json_agg(json_build_object(
        'row_no', d.row_no, 'event_id', d.event_id, 'business_id', d.business_id,
        'version', d.version, 'outcome', d.outcome, 'reason', d.reason,
        'processed_at', d.processed_at, 'payload', d.payload::text
    ) ORDER BY d.row_no))
FROM ingestion.runs r JOIN ingestion.batches b USING(batch_id)
JOIN ingestion.records d USING(run_id)
WHERE r.status='SUCCEEDED'
GROUP BY r.run_id, b.batch_id ORDER BY r.run_id
"""


def export(root, origin):
    if not origin.strip():
        raise ValueError("assign a stable database generation name")
    with session() as db:
        # Re-scan this small catalog, including lower IDs that finished late.
        known = []
        for receipt in (root / "receipts" / digest(origin.encode())).glob("*.done"):
            run_id = int(receipt.stem)
            read_verified(root, digest(encoded([origin, run_id])))
            known.append(run_id)
        sql = SNAPSHOT
        if known:
            ids = ",".join(map(str, known))
            sql = sql.replace("GROUP BY", f"AND r.run_id NOT IN ({ids}) GROUP BY")
        deliveries = db.query(sql)
    for delivery in deliveries:
        key = land(root, origin, delivery)
        receipt = root / "receipts" / digest(origin.encode()) / f"{delivery['run_id']}.done"
        write_once(receipt, key.encode())
    return len(deliveries)
