"""Separate real-Spark integration suite. The shell harness supplies a fresh M03 export."""
import json
import shutil
import sys
import time
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from delta.tables import DeltaTable
from pyspark.sql import functions as F

from reconciliation_integration import demonstrate
from processing.export import digest
from processing.quality import TABLES, decide
from processing.runner import merge, process
from processing.spark_session import start
from processing.state import pending, verified_paths


def interrupt(expected):
    def fail(point):
        if expected == point:
            raise InterruptedError(point)
    return fail


def expect_interruption(spark, root, point):
    before = pending(root)
    try:
        process(spark, root, interrupt(point), once=True)
    except InterruptedError as exc:
        assert str(exc) == point
        assert pending(root) == before
        print("Recovered pending group at", point)
    else:
        raise AssertionError(f"failed to reach {point}")


def balance(frame):
    row = frame.agg(F.count("*"), F.sum("amount")).first()
    return tuple(row)


def history(spark, path):
    rows = DeltaTable.forPath(spark, str(path)).history(10).select("version", "operation").collect()
    return sorted(tuple(row) for row in rows)


def contracts(spark, bronze, current):
    # Make adversarial rows from a real capture, without corrupting the source DB.
    seed = bronze.where("source='gateway' AND business_id='P1' AND outcome='accepted'").first().asDict()
    payload = json.loads(seed["payload"])
    cases = []

    def case(label, **extra):
        row = dict(seed, record_id=label, scope=label)
        row.update(extra)
        cases.append(row)

    case("valid")
    case("optional", payload=json.dumps(dict(payload, note="optional")))
    case("money", payload=json.dumps(dict(payload, amount=-10)))
    case("fraction", payload=json.dumps(dict(payload, amount=1.5)))
    case("incompatible", payload=json.dumps(dict(payload, amount="100000")))
    case("missing", payload=json.dumps({"payment_id": "P1"}))
    case("shape", payload="[]")
    case("timestamp", payload=json.dumps(dict(payload, occurred_at="invalid")))
    case("status", payload=json.dumps(dict(payload, status="unknown")))
    case("schema", schema_version=2)
    case("null", business_id=None)
    case("event", event_id=None)
    case("collision1", scope="collision")
    case("collision2", scope="collision", payload=json.dumps(dict(payload, amount=200)))
    case("original", scope="demo")
    case("conflict", scope="demo", payload=json.dumps(dict(payload, amount=50)))
    case("immutable", version=1)
    case("large", payload=json.dumps(dict(payload, amount=9007199254740993)))
    case("duplicate1", scope="same")
    case("duplicate2", scope="same")
    # Equal versions disagreeing in one group must never win by input order.
    records = spark.createDataFrame(cases, schema=bronze.schema)
    decisions = {r.record_id: r for r in decide(records, current)
                 .select("record_id", "action", "error", "amount").collect()}
    for key in ("valid", "optional", "large"):
        assert decisions[key].action == "inserted", decisions[key]
    assert decisions["large"].amount == 9007199254740993
    assert decisions["duplicate1"].action == "inserted"
    assert decisions["duplicate2"].action == "duplicate"
    assert decisions["original"].action == "unchanged"
    for key, row in decisions.items():
        if key not in ("valid", "optional", "large", "original", "duplicate1", "duplicate2"):
            assert row.action == "rejected", row
    for key in ("collision1", "collision2", "conflict"):
        assert decisions[key].error == "version_conflict"
    print("Schema and conflict cases", len(decisions))


def check_parsed_tamper(spark, root):
    """Exercise the real processing entry point without changing the retained demo."""
    with TemporaryDirectory() as tmp:
        clone = Path(tmp)
        for name in ("inputs", "integrity", "evidence", "metadata", "bronze"):
            if (root / name).exists():
                shutil.copytree(root / name, clone / name)
        group, keys = pending(clone)
        path = next(p for p in (clone / "inputs").glob("*.json")
                    if json.loads(p.read_bytes())[0]["run_id"] == 3)
        trusted = path.read_bytes()
        changed = trusted.replace(b"30000", b"30001", 1)
        assert changed != trusted
        path.write_bytes(changed)
        try:
            process(spark, clone)
        except ValueError as exc:
            assert "parsed input digest mismatch" in str(exc)
        else:
            raise AssertionError("modified amount reached processing")
        assert pending(clone) == (group, keys)
        assert {f.name for f in group.iterdir()} == {"inputs.json"}
        assert (clone / "bronze").exists() == (root / "bronze").exists()
        assert not (clone / "quality").exists() and not (clone / "silver").exists()
        path.write_bytes(trusted)
        assert len(verified_paths(clone, keys)) == len(keys)


def run_checks(spark, root):
    first = pending(root)[0]
    check_parsed_tamper(spark, root)
    expect_interruption(spark, root, "bronze")
    check_parsed_tamper(spark, root)
    print("PASS: parsed tamper blocked before Bronze and during recovery")
    bronze_path = root / "bronze" / first.name
    parts = list(bronze_path.glob("*.parquet"))
    original = [digest(p.read_bytes()) for p in parts]
    bronze = spark.read.parquet(str(bronze_path))
    assert len(parts) == 1
    assert bronze.count() == 23
    assert bronze.select("record_id").distinct().count() == 23
    for row in bronze.select("checksum", "evidence").distinct().collect():
        assert digest((root / row.evidence).read_bytes()) == row.checksum
    projected = bronze.where("source='gateway'").select("run_id", "row_no")
    projected.explain()
    begin = time.monotonic()
    assert projected.count() == 9
    print("Projection experiment: rows=23 gateway=9 files=", len(parts),
          "bytes=", sum(p.stat().st_size for p in parts),
          "warm filtered count seconds=", round(time.monotonic() - begin, 3))
    expect_interruption(spark, root, "gateway")
    expect_interruption(spark, root, "manifest")
    first_report = process(spark, root, once=True)[0]
    print("Initial", first_report)
    assert [digest(p.read_bytes()) for p in parts] == original
    assert len(list((root / "bronze").iterdir())) == 1
    assert sum(r["count"] for r in first_report if r["action"] == "inserted") == 20
    assert sum(r["count"] for r in first_report if r["action"] == "duplicate") == 1
    quarantine = spark.read.parquet(str(root / "quarantine" / first.name))
    assert sorted((r.stage, r.error) for r in quarantine.collect()) == [
        ("M03", "amount"), ("M03", "conflict")]
    paths = {s: root / "silver" / name for s, name in TABLES.items()}

    def read(source, version=None):
        reader = spark.read.format("delta")
        if version is not None:
            reader = reader.option("versionAsOf", version)
        return reader.load(str(paths[source]))

    for source, result in {"gateway": (6, 340000), "bank": (6, 407510),
                           "payments": (8, 450000)}.items():
        assert balance(read(source)) == result
        print("Initial", source, result, history(spark, paths[source]))
    contracts(spark, bronze, read("gateway"))
    previous = history(spark, paths["payments"])[-1][0]
    second = pending(root)[0]
    incremental = process(spark, root)[0]
    print("Increment", incremental)
    counts = Counter()
    for r in incremental:
        counts[r["action"]] += r["count"]
    assert counts == {"inserted": 2, "updated": 1}
    assert balance(read("gateway").where("scope='demo'")) == (6, 340000)
    assert balance(read("gateway").where("scope='history'")) == (1, 100000)
    assert balance(read("bank")) == (6, 407510)
    old = read("payments", previous)
    assert balance(old) == (8, 450000)
    assert balance(read("payments")) == (9, 451600)
    assert spark.read.parquet(str(root / "bronze" / second.name)).count() == 3
    print("Final gateway demo 6/340000, historical 1/100000, bank 6/407510")
    print("Final gateway history", history(spark, paths["gateway"]))
    timeline = history(spark, paths["payments"])
    assert timeline[-1][0] > previous and timeline[-1][1] == "MERGE"
    print("Payment history", timeline, "time travel", previous, "8/450000 -> 9/451600")
    assert not process(spark, root)
    assert history(spark, paths["payments"]) == timeline
    assert (second / "complete.json").exists()
    assert len(list((root / "quarantine").iterdir())) == 1
    assert len(list((root / "bronze").iterdir())) == 2
    current = read("payments")
    old_rows = bronze.where("source='payments'")
    replay = decide(old_rows, current)
    assert {r.action: r["count"] for r in replay.groupBy("action").count().collect()} == {
        "unchanged": 7, "superseded": 1}
    # Independently challenge the MERGE guard, bypassing upstream classification.
    merge(spark, old, paths["payments"])
    assert balance(read("payments")) == (9, 451600)
    assert read("payments").where("business_id='P1' AND version=9 AND amount=100100").count() == 1
    assert current.join(bronze.unionByName(spark.read.parquet(str(root / "bronze" / second.name))),
                        "record_id", "left_anti").count() == 0
    with TemporaryDirectory(dir=root) as sandbox:
        path = str(Path(sandbox) / "evolution")
        spark.range(1).write.format("delta").save(path)
        spark.sql(f"ALTER TABLE delta.`{path}` ADD COLUMNS (note STRING)")
        assert spark.read.format("delta").load(path).first().note is None
    print("PASS: replay, time travel, stale guard, schema addition, lineage and recovery")
    demonstrate(spark, root, previous, timeline[-1][0], history(spark, paths["bank"])[-1][0])


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    before = time.monotonic()
    session = start(root)
    try:
        print("Spark", session.version, "startup seconds", round(time.monotonic() - before, 3))
        sc = session.sparkContext
        assert sc.master == "local[2]" and sc.defaultParallelism == 2
        assert sc.getConf().get("spark.driver.memory") == "1g"
        assert sc.uiWebUrl is None
        assert session.conf.get("spark.sql.shuffle.partitions") == "4"
        assert session.conf.get("spark.sql.session.timeZone") == "UTC"
        print("Runtime", sc.master, "heap", sc.getConf().get("spark.driver.memory"),
              "partitions", session.conf.get("spark.sql.shuffle.partitions"), "UTC, UI off")
        run_checks(session, root)
    finally:
        session.stop()
