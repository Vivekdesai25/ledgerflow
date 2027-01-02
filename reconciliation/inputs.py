"""Bounded operational snapshots and their matching Silver versions."""
import json
from datetime import UTC, datetime, timedelta

from processing.export import digest, encoded, write_once

COLUMNS = {
    "orders": "order_id merchant_id amount",
    "payment_attempts": "attempt_id order_id gateway_id status",
    "merchant_fee_rules": "rule_id merchant_id gateway_id effective_from rate_bps",
    "refunds": "refund_id payment_id amount status requested_at",
    "settlements": "settlement_id merchant_id gateway_id reported_at due_at",
    "settlement_items": "settlement_id payment_id charged_fee",
    "payments": "payment_id attempt_id rule_id amount captured_at",
    "bank_transactions": "bank_id settlement_id amount credited_at",
}


def utc(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("explicit UTC offset required")
    return stamp.astimezone(UTC).isoformat(timespec="microseconds")


def snapshot(db, root, wave):
    # One PostgreSQL statement, including independent completeness witnesses.
    selects = []
    for table, names in COLUMNS.items():
        cols = ", ".join(names.split())
        selects.append(f"'{table}', (SELECT coalesce(jsonb_agg(t ORDER BY {cols}), '[]') "
                       f"FROM (SELECT {cols} FROM source.{table}) t)")
    data, = db.query("SELECT jsonb_build_object(" + ", ".join(selects) + ")")
    content = encoded(data)
    folder = root / "support"
    write_once(folder / f"{wave}.sha256", digest(content).encode())
    write_once(folder / f"{wave}.json", content)


def facts(spark, root, wave, payment_version, bank_version):
    folder = root / "support"
    raw = (folder / f"{wave}.json").read_bytes()
    if digest(raw).encode() != (folder / f"{wave}.sha256").read_bytes():
        raise ValueError("support snapshot changed, restore trusted export")
    data = json.loads(raw)
    data["lineage"] = dict(snapshot=digest(raw), wave=wave, payments=payment_version,
                           bank=bank_version, origin="lab")
    sources = [
        ("payments", "payments_current", payment_version, "source.payments",
         "business_id payment_id, attempt_id, rule_id", "captured_at"),
        ("bank_transactions", "bank_transactions", bank_version, "demo",
         "event_id bank_id, business_id settlement_id", "credited_at"),
    ]
    for key, table, version, scope, ids, stamp in sources:
        source = "payments" if key == "payments" else "bank"
        frame = (spark.read.format("delta").option("versionAsOf", version)
                 .load(str(root / "silver" / table))
                 .where(f"origin='lab' AND source='{source}' AND scope='{scope}'")
                 .selectExpr(*ids.split(", "), "amount", "version", "record_id", "run_id",
                             "unix_micros(event_time) AS micros")
                 .orderBy(COLUMNS[key].split()[0]))
        rows = [r.asDict() for r in frame.limit(1001).collect()]
        if len(rows) > 1000:
            raise ValueError("local reconciliation limit exceeded")
        for row in rows:
            row[stamp] = (datetime(1970, 1, 1, tzinfo=UTC)
                          + timedelta(microseconds=row.pop("micros"))).isoformat()
        def witness(records):
            return sorted(tuple(utc(r[c]) if c == stamp else r[c]
                                for c in COLUMNS[key].split()) for r in records)
        if witness(rows) != witness(data[key]):
            raise ValueError(f"{key} does not match {wave} snapshot")
        data[key] = rows
    return data
