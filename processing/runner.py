"""Publish immutable Bronze groups, then resume their Delta writes independently."""
import argparse
import json
from functools import reduce
from pathlib import Path

from processing.export import encoded, export, write_once
from processing.spark_session import settings, start
from processing.state import pending, publish, writer


def merge(spark, changes, target):
    from delta.tables import DeltaTable
    from processing.quality import SILVER

    changes = changes.select(*SILVER)
    table = (DeltaTable.createIfNotExists(spark).location(str(target))
             .addColumns(changes.schema).execute())
    (table.alias("t").merge(changes.alias("s"),
        "t.source=s.source AND t.scope=s.scope AND t.business_id=s.business_id")
     .whenMatchedUpdateAll(condition="s.source='payments' AND s.version > t.version")
     .whenNotMatchedInsertAll().execute())


def process(spark, root, inject=lambda point: None, *, once=False):
    from processing.quality import BRONZE, TABLES, decide

    compression = settings()["compression"]
    tables = {s: root / "silver" / name for s, name in TABLES.items()}
    reports = []
    with writer(root):
        while work := pending(root):
            group, keys = work
            bronze = root / "bronze" / group.name
            plan = root / "quality" / group.name
            if not bronze.exists():
                paths = [str(root / "inputs" / f"{key}.json") for key in keys]
                df = spark.read.schema(BRONZE).option("mode", "FAILFAST").json(paths)
                publish(df, bronze, compression)
            inject("bronze")
            if not plan.exists():
                history = [spark.read.format("delta").load(str(p)) for p in tables.values()
                           if (p / "_delta_log").exists()]
                current = reduce(lambda x, y: x.unionByName(y), history) if history else None
                publish(decide(spark.read.parquet(str(bronze)), current), plan, compression)
            decisions = spark.read.parquet(str(plan))
            counts = [row.asDict() for row in decisions.groupBy("source", "action").count().collect()]
            if any(r["action"] == "rejected" for r in counts):
                target = root / "quarantine" / group.name
                if not target.exists():
                    publish(decisions.where("action='rejected'"), target, compression)
            for source, path in tables.items():
                if not any(r["source"] == source and r["action"] in ("inserted", "updated")
                           for r in counts):
                    continue
                marker = group / f"{source}.done"
                if not marker.exists():
                    merge(spark, decisions.where(f"source='{source}' AND action IN ('inserted','updated')"), path)
                    inject(source)
                    write_once(marker, b"committed")
            inject("manifest")
            write_once(group / "complete.json", encoded(counts))
            reports.append(counts)
            if once:
                break
    return reports


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["export", "process"])
    parser.add_argument("--origin", help="stable ID of this PostgreSQL generation")
    parser.add_argument("--root", type=Path, default=Path(settings()["root"]))
    args = parser.parse_args()
    root = args.root.resolve()
    if args.command == "export":
        if not args.origin:
            parser.error("export requires --origin")
        with writer(root):
            print("new committed runs", export(root, args.origin))
    else:
        spark = start(root)
        try:
            print(json.dumps(process(spark, root)))
        finally:
            spark.stop()


if __name__ == "__main__":
    main()
