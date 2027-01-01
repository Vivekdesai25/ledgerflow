"""Run from the project root against a dedicated LedgerFlow PostgreSQL container."""
import argparse
import json
import csv

from ingestion.database import session
from ingestion.runner import run


def main():
    parser = argparse.ArgumentParser(prog="python3 -m ingestion")
    commands = parser.add_subparsers(dest="mode", required=True)
    for name in ("full", "incremental", "backfill"):
        sub = commands.add_parser(name)
        sub.add_argument("source", choices=("gateway", "bank", "payments"))
        sub.add_argument("path", nargs="?")
        sub.add_argument("--scope", help="stable producer namespace for files")
        sub.add_argument("--through", type=int, help="inclusive backfill change ID")
    commands.add_parser("replay").add_argument("batch_id", type=int)
    commands.add_parser("audit")
    args = vars(parser.parse_args())
    try:
        with session() as db:
            if args["mode"] == "audit":
                result = db.query("""SELECT to_jsonb(r) || jsonb_build_object(
                    'source',b.source,'scope',b.scope) FROM ingestion.runs r
                    JOIN ingestion.batches b USING(batch_id) ORDER BY run_id DESC LIMIT 20""")
            else:
                if args["mode"] == "replay":
                    args.update(source=None, scope=None)
                elif args["source"] == "payments" and not args["scope"]:
                    args["scope"] = "source.payments"
                result = run(db, **args)
            print(json.dumps(result, indent=2))
    except (KeyError, ValueError, OSError, RuntimeError, csv.Error) as exc:
        parser.exit(1, f"{type(exc).__name__}: check input contract, container and audit history\n")


if __name__ == "__main__":
    main()
