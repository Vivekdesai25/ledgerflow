"""Small synthetic source snapshot. No test labels enter the source."""
import argparse
import csv
import json
import random
import sys
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path

from generators.money import fee


def generate(seed=42, day="2027-01-01"):
    rng = random.Random(seed)
    start = datetime.strptime(day, "%Y-%m-%d").replace(hour=6, tzinfo=UTC)

    def stamp(minutes):
        return (start + timedelta(minutes=minutes)).isoformat()

    tables = {}

    def add(table, **row):
        tables.setdefault(table, []).append(row)

    for n in range(1, 4):
        add("customers", customer_id=f"C{n}")
    add("merchants", merchant_id="M1")
    add("payment_gateways", gateway_id="G1")
    pair = dict(merchant_id="M1", gateway_id="G1")
    add("merchant_fee_rules", rule_id="R1", **pair, effective_from=stamp(-1440), rate_bps=230)

    events = []
    groups = {}
    # Order 2 fails. Orders 8 and 9 share a single deposit.
    for n, amount in enumerate((100000, 8000, 20000, 30000, 40000, 50000, 60000, 70000, 80000), 1):
        order, attempt, payment = f"O{n}", f"A{n}", f"P{n}"
        add("orders", order_id=order, customer_id=f"C{rng.randint(1, 3)}",
            merchant_id="M1", amount=amount, ordered_at=stamp(n - 3))
        if n == 1:
            add("payment_attempts", attempt_id="A0", order_id=order, gateway_id="G1",
                status="failed", attempted_at=stamp(n - 2))
        add("payment_attempts", attempt_id=attempt, order_id=order, gateway_id="G1",
            status="failed" if n == 2 else "captured", attempted_at=stamp(n - 1))
        if n == 2:
            continue
        add("payments", payment_id=payment, attempt_id=attempt, rule_id="R1",
            amount=amount, captured_at=stamp(n))
        event = dict(event_id=f"E{n}", payment_id=payment, amount=amount,
                     status="captured", occurred_at=stamp(n))
        events.append(event)
        if n == 4:
            events.append(event.copy())
        refund = 12500 if n == 6 else 0
        if refund:
            add("refunds", refund_id="F6", payment_id=payment, amount=refund,
                status="succeeded", requested_at=stamp(30))
        batch = f"S{min(n, 8)}"
        charged = fee(amount, 230) + (100 if n == 5 else 0)
        groups.setdefault(batch, []).append((payment, charged, amount - refund - charged, n))

    for batch, items in groups.items():
        add("settlements", settlement_id=batch, **pair, reported_at=stamp(60),
            due_at=stamp(1440 + max(item[3] for item in items)))
        for payment, charged, _, _ in items:
            add("settlement_items", settlement_id=batch, payment_id=payment, charged_fee=charged)
        if batch != "S3":
            add("bank_transactions", bank_id="B" + batch[1:], settlement_id=batch,
                amount=sum(item[2] for item in items), credited_at=stamp(1500 if batch == "S7" else 600))
    return tables, events


def emit_seed(tables, stream):
    """psql input for a new, empty schema. Only generated identifiers and values."""
    print("BEGIN;", file=stream)
    writer = csv.writer(stream, lineterminator="\n")
    for name, rows in tables.items():
        if not rows:
            continue
        columns = ", ".join(rows[0])
        print(f"COPY source.{name} ({columns}) FROM STDIN WITH CSV;", file=stream)
        writer.writerows(row.values() for row in rows)
        print(r"\.", file=stream)
    print("COMMIT;", file=stream)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("format", choices=["seed", "gateway", "bank", "settlements"])
    parser.add_argument("--seed", type=int, default=42)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--day")
    mode.add_argument("--config", type=Path)
    args = parser.parse_args()
    try:
        if args.config:
            from generators.sample import Settings, sample

            settings = Settings(**tomllib.loads(args.config.read_text()))
            tables, events = sample(settings, args.seed)
        else:
            tables, events = generate(args.seed, args.day or "2027-01-01")
    except (OSError, TypeError, ValueError, OverflowError) as exc:
        parser.error(str(exc))
    if args.format == "seed":
        emit_seed(tables, sys.stdout)
    elif args.format == "bank":
        rows = tables["bank_transactions"]
        writer = csv.DictWriter(sys.stdout, fieldnames=["bank_id", "settlement_id", "amount", "credited_at"])
        writer.writeheader()
        writer.writerows(rows)
    elif args.format == "gateway":
        print(json.dumps(events, indent=2))
    else:
        print(json.dumps({k: tables[k] for k in ("settlements", "settlement_items")}, indent=2))
