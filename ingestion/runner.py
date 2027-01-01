"""Serialize small deliveries, persist evidence, then atomically classify and checkpoint."""
import csv
import hashlib
import json
import re
from pathlib import Path

from ingestion.database import literal as q
from ingestion.validation import config, normalize, parse


class Interrupted(Exception):
    """Used only by integration tests and the isolated demonstration."""


def extract(db, lower, through):
    # One statement snapshot fixes the visible upper boundary.
    bound = "" if through is None else f"AND change_id <= {int(through)}"
    rows = db.query(f"""
        SELECT payload || jsonb_build_object('change_id',change_id,'changed_at',changed_at)
        FROM ingestion.payment_changes WHERE change_id > {int(lower)} {bound}
        ORDER BY change_id""")
    return json.dumps(rows, sort_keys=True).encode()


def register(db, source, scope, mode, raw, filename, previous, version):
    digest = hashlib.sha256(raw).hexdigest()
    existing = db.query(f"""SELECT batch_id FROM ingestion.batches WHERE source={q(source)}
        AND scope={q(scope)} AND schema_version={version} AND checksum={q(digest)}""")
    batch = existing[0] if existing else db.query(f"""
        INSERT INTO ingestion.batches(source,scope,schema_version,checksum,evidence)
        VALUES ({q(source)},{q(scope)},{version},{q(digest)},decode('{raw.hex()}','hex'))
        RETURNING batch_id""")[0]
    return db.query(f"""
        INSERT INTO ingestion.runs(batch_id,filename,attempt,mode,previous_mark,new_mark)
        SELECT {batch},{q(filename)},count(*)+1,{q(mode)},{previous},{previous}
        FROM ingestion.runs WHERE batch_id={batch}
        RETURNING to_jsonb(runs)""")[0]


def classify(db, run_id, number, row, c, source, scope):
    reason = payload = event = business = None
    version = 0
    try:
        data = normalize(row, c)
    except ValueError as exc:
        outcome, reason = "rejected", str(exc)
    else:
        event = str(data[c["event"]])
        business = data[c["business"]]
        version = int(event) if c["strategy"] == "change_log" else 0
        # Ignore the transport ID when comparing immutable business facts.
        data.pop(c["event"])
        payload = json.dumps(data, sort_keys=True)
        matches = db.query(f"""
            SELECT to_json(payload = {q(payload)}::jsonb)
            FROM ingestion.records
            WHERE source={q(source)} AND scope={q(scope)} AND outcome <> 'rejected'
              AND (event_id={q(event)} OR (business_id={q(business)} AND version={version}))
            """)
        if not matches:
            outcome = "accepted"
        elif all(matches):
            outcome = "duplicate"
        else:
            outcome, reason = "rejected", "conflict"
    db.query(f"""
        INSERT INTO ingestion.records
        (run_id,row_no,source,scope,event_id,business_id,version,outcome,reason,payload)
        VALUES ({run_id},{number},{q(source)},{q(scope)},{q(event)},{q(business)},
                {version},{q(outcome)},{q(reason)},{q(payload)}::jsonb)""")
    return outcome


def run(db, source, scope, mode, path=None, *, batch_id=None, through=None, inject=None):
    if not db.query("SELECT to_json(pg_try_advisory_lock(31001))")[0]:
        raise RuntimeError("ingestion busy")
    try:
        return process(db, source, scope, mode, path, batch_id, through, inject)
    finally:
        if db.process.poll() is None:
            # Close an open transaction even if a worker exits via SystemExit.
            db.query("ROLLBACK; SELECT to_json(pg_advisory_unlock(31001))")


def process(db, source, scope, mode, path, batch_id, through, inject):
    if mode not in ("full", "incremental", "replay", "backfill"):
        raise ValueError("unknown mode")
    if mode == "replay":
        saved = db.query(f"""SELECT json_build_object('source',source,'scope',scope,
            'bytes',encode(evidence,'hex')) FROM ingestion.batches WHERE batch_id={int(batch_id)}""")
        if not saved:
            raise ValueError("unknown batch")
        source, scope = saved[0]["source"], saved[0]["scope"]
        raw, filename = bytes.fromhex(saved[0]["bytes"]), f"batch-{batch_id}"
    c = config(source)
    database = c["strategy"] == "change_log"
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}", scope or ""):
        raise ValueError("supply a stable source scope")
    if database and scope != "source.payments":
        raise ValueError("use source.payments scope")
    if through is not None and not (database and mode == "backfill" and through > 0):
        raise ValueError("through is only for a positive PostgreSQL backfill boundary")

    # Only the lock holder can have a live run. A dead connection releases the lock.
    db.query("""UPDATE ingestion.runs SET status='INTERRUPTED',finished_at=clock_timestamp(),
              error_code='lost_session',rolled_back=records_read WHERE status='RUNNING'""")
    previous = db.query(f"""SELECT coalesce(max(position),0) FROM ingestion.watermarks
                            WHERE source={q(source)} AND scope={q(scope)}""")[0]
    if mode != "replay":
        if database:
            if path is not None:
                raise ValueError("database extraction takes no path")
            raw = extract(db, previous if mode == "incremental" else 0, through)
            filename = "source.payments"
        else:
            if not path:
                raise ValueError("file required")
            raw, filename = Path(path).read_bytes(), Path(path).name
    attempt = register(db, source, scope, mode, raw, filename, previous, c["schema_version"])
    return apply_batch(db, attempt, c, raw, source, scope, inject)


def apply_batch(db, attempt, c, raw, source, scope, inject):
    def boundary(name):
        if inject:
            inject(name)

    database = c["strategy"] == "change_log"
    previous, mode = attempt["previous_mark"], attempt["mode"]
    rid, batch = attempt["run_id"], attempt["batch_id"]
    try:
        boundary("registered")
        rows = parse(raw, c)
        count = len(rows)
        db.query(f"UPDATE ingestion.runs SET records_read={count},rolled_back={count} WHERE run_id={rid}")
        prior = db.query(f"""SELECT to_json(EXISTS(SELECT 1 FROM ingestion.runs
                         WHERE batch_id={batch} AND status='SUCCEEDED'))""")[0]
        # A backfill can register the exact range a normal reader must still checkpoint.
        catch_up = (database and rows and mode in ("full", "incremental")
                    and rows[-1][c["watermark"]] > previous)
        if (prior and not catch_up) or not count:
            return db.query(f"""UPDATE ingestion.runs SET status='SKIPPED',duplicates={count},
                rolled_back=0,finished_at=clock_timestamp() WHERE run_id={rid}
                RETURNING to_jsonb(runs)""")[0]

        db.query("BEGIN")
        counts = dict(accepted=0, duplicate=0, rejected=0)
        for number, row in enumerate(rows, 1):
            counts[classify(db, rid, number, row, c, source, scope)] += 1
            boundary("processing")
        boundary("staged")
        new = previous
        backfill_retry = mode == "replay" and db.query(f"""
            SELECT to_json(mode='backfill') FROM ingestion.runs
            WHERE batch_id={batch} ORDER BY attempt LIMIT 1""")[0]
        if mode != "backfill" and not backfill_retry:
            new = max(previous, rows[-1][c["watermark"]] if database else batch)
        boundary("before_watermark")
        if new > previous:
            db.query(f"""INSERT INTO ingestion.watermarks VALUES ({q(source)},{q(scope)},{new},{rid})
                ON CONFLICT (source,scope) DO UPDATE SET position=excluded.position,
                run_id=excluded.run_id""")
        result = db.query(f"""UPDATE ingestion.runs SET status='SUCCEEDED',
            accepted={counts['accepted']},duplicates={counts['duplicate']},
            rejected={counts['rejected']},rolled_back=0,new_mark={new},
            finished_at=clock_timestamp() WHERE run_id={rid} RETURNING to_jsonb(runs)""")[0]
        db.query("COMMIT")
    except (Exception, KeyboardInterrupt) as exc:
        if db.process.poll() is not None:
            raise
        db.query("ROLLBACK")
        interrupted = isinstance(exc, (Interrupted, KeyboardInterrupt))
        status = "INTERRUPTED" if interrupted else "FAILED"
        code = "file_schema" if isinstance(exc, (ValueError, csv.Error)) else type(exc).__name__
        db.query(f"""UPDATE ingestion.runs SET status={q(status)},error_code={q(code)},
            finished_at=clock_timestamp() WHERE run_id={rid} AND status='RUNNING'""")
        raise
    boundary("committed")
    return result
