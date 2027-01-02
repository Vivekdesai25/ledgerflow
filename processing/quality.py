"""Typed Spark expressions. Never reinterpret a quarantined M03 row as a valid fact."""
from pyspark.sql import Window, functions as F

BRONZE = """
    origin STRING, input_id STRING, record_id STRING, evidence STRING, checksum STRING,
    source STRING, scope STRING, schema_version INT, run_id BIGINT, batch_id BIGINT,
    attempt INT, mode STRING, filename STRING, row_no INT, event_id STRING, business_id STRING,
    version BIGINT, outcome STRING, reason STRING, received_at STRING, committed_at STRING,
    processed_at STRING, payload STRING
"""
PAYLOAD = """
    payment_id STRING, settlement_id STRING, amount BIGINT, status STRING,
    occurred_at STRING, credited_at STRING, captured_at STRING, changed_at STRING,
    attempt_id STRING, rule_id STRING, _corrupt_record STRING
"""
KEY = ["source", "scope", "business_id"]
TABLES = {"gateway": "gateway_captures", "bank": "bank_transactions",
          "payments": "payments_current"}
SILVER = KEY + [
    "event_id", "version", "amount", "event_time", "kind", "attempt_id", "rule_id",
    "changed_at", "record_id", "run_id", "batch_id", "row_no", "checksum", "origin",
    "received_at", "processed_at", "transformed_at", "fingerprint",
]


def blank(field):
    return F.col(field).isNull() | (F.length(F.trim(F.col(field))) == 0)


def typed(frame):
    source = F.col("source")
    db = source == "payments"
    gateway = source == "gateway"
    bank = source == "bank"
    data = frame.withColumn("p", F.from_json("payload", PAYLOAD))
    stamp = (F.when(gateway, F.col("p.occurred_at")).when(bank, F.col("p.credited_at"))
             .otherwise(F.col("p.captured_at")))
    business = F.when(bank, F.col("p.settlement_id")).otherwise(F.col("p.payment_id"))
    data = data.withColumns({
        "amount": F.col("p.amount"),
        "event_time": F.try_to_timestamp(stamp),
        "kind": F.when(bank, "credit").when(gateway, "capture").otherwise("payment"),
        "attempt_id": F.col("p.attempt_id"), "rule_id": F.col("p.rule_id"),
        "changed_at": F.try_to_timestamp("p.changed_at"),
        "transformed_at": F.current_timestamp(),
    })
    failure = (F.when(F.col("outcome") == "rejected", F.coalesce("reason", F.lit("rejected")))
               .when(~F.col("schema_version").eqNullSafe(1), "schema_version")
               .when(~source.isin(*TABLES) | blank("source"), "source")
               .when(blank("scope") | blank("business_id") | blank("event_id"), "identifier")
               .when(blank("payload") | F.col("p._corrupt_record").isNotNull(), "payload")
               .when(~business.eqNullSafe(F.col("business_id")), "business_key")
               .when(F.col("amount").isNull() | (F.col("amount") <= 0), "amount")
               .when(F.col("event_time").isNull() |
                     ~stamp.rlike(r"(Z|[+-]\d\d:\d\d)$"), "timestamp")
               .when(gateway & ~F.col("p.status").eqNullSafe("captured"), "status")
               .when(db & (blank("attempt_id") | blank("rule_id") | F.col("changed_at").isNull()),
                     "payment_fields")
               .when(F.col("version").isNull() |
                     (db & ((F.col("version") <= 0) |
                            (F.col("event_id") != F.col("version").cast("string")))) |
                     (~db & (F.col("version") != 0)), "version")
               .when(~F.col("outcome").isin("accepted", "duplicate") | blank("outcome"), "outcome"))
    facts = F.struct("amount", "event_time", "kind", "attempt_id", "rule_id", "changed_at")
    return data.withColumns({"error": failure, "fingerprint": F.sha2(F.to_json(facts), 256)}).drop("p")


def decide(frame, current):
    """Resolve same-version differences before ranking valid updates."""
    data = typed(frame)
    eligible = F.col("error").isNull() & (F.col("outcome") == "accepted")
    if current is None:
        data = data.withColumns({"old_version": F.lit(None).cast("long"),
                                 "old_hash": F.lit(None).cast("string")})
    else:
        data = data.join(current.select(*KEY, F.col("version").alias("old_version"),
                                        F.col("fingerprint").alias("old_hash")), KEY, "left")
    same = F.col("version") == F.col("old_version")
    data = data.withColumn("error", F.when(
        eligible & same & (F.col("fingerprint") != F.col("old_hash")), "version_conflict"
    ).otherwise(F.col("error")))
    revision = Window.partitionBy(*KEY, "version")
    fingerprint = F.when(eligible, F.col("fingerprint"))
    disagreement = F.min(fingerprint).over(revision) != F.max(fingerprint).over(revision)
    data = data.withColumn("error", F.when(eligible & disagreement, "version_conflict")
                           .otherwise(F.col("error")))
    rank = Window.partitionBy(*KEY).orderBy(
        eligible.desc(), F.desc("version"), F.asc("record_id"))
    data = data.withColumns({"priority": F.row_number().over(rank),
                             "highest": F.max(F.when(eligible, F.col("version")))
                                         .over(Window.partitionBy(*KEY))})
    action = (F.when(F.col("error").isNotNull(), "rejected")
              .when(F.col("outcome") == "duplicate", "duplicate")
              .when((F.col("version") < F.col("highest")) |
                    (F.col("version") < F.col("old_version")), "superseded")
              .when(F.col("priority") > 1, "duplicate")
              .when(same, "unchanged")
              .when(F.col("old_version").isNull(), "inserted")
              .otherwise("updated"))
    stage = (F.when(F.col("outcome") == "rejected", "M03")
             .when(F.col("error").isNotNull(), "M04"))
    return (data.withColumns({"action": action, "stage": stage})
            .drop("priority", "highest", "old_version", "old_hash"))
