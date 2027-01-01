"""Checks for the small, complete M02 snapshot, before general ingestion."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from generators.money import fee


def index(rows, key):
    result = {row[key]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError(f"duplicate {key}")
    return result


def require(condition, message):
    if not condition:
        raise ValueError(message)


def instant(text):
    value = datetime.fromisoformat(text)
    require(value.tzinfo is not None, "timezone required")
    return value


def inspect_snapshot(tables, events, as_of):
    def by(table, key):
        return index(tables[table], key)

    customers = by("customers", "customer_id")
    merchants = by("merchants", "merchant_id")
    gateways = by("payment_gateways", "gateway_id")
    orders = by("orders", "order_id")
    attempts = by("payment_attempts", "attempt_id")
    payments = by("payments", "payment_id")
    rules = by("merchant_fee_rules", "rule_id")
    batches = by("settlements", "settlement_id")
    items = by("settlement_items", "payment_id")
    credits = by("bank_transactions", "settlement_id")
    by("bank_transactions", "bank_id")
    by("refunds", "refund_id")
    require(items.keys() <= payments.keys(), "capture allocation mismatch")
    require(credits.keys() <= batches.keys(), "unknown bank reference")
    require({i["settlement_id"] for i in items.values()} == batches.keys(), "bad batch")
    for order in orders.values():
        require(order["customer_id"] in customers and order["merchant_id"] in merchants,
                "unknown order party")
    check_attempts(attempts, orders, gateways, payments)
    returned = refund_totals(tables["refunds"], payments)
    totals, mismatches = expected_cash(payments, attempts, orders, rules, items, batches, returned)
    check_timing(tables, orders, attempts, payments, items, batches, credits)
    result = dict(cash=compare_credits(totals, batches, credits, as_of),
                duplicate_events=duplicate_events(events, payments), wrong_fees=sorted(mismatches))
    if payments.keys() - items.keys():
        result["unallocated"] = sorted(payments.keys() - items.keys())
    return result


def check_timing(tables, orders, attempts, payments, items, batches, credits):
    latest = {}
    for attempt in attempts.values():
        order = orders[attempt["order_id"]]
        require(instant(order["ordered_at"]) <= instant(attempt["attempted_at"]), "early attempt")
    for pid, p in payments.items():
        capture = instant(p["captured_at"])
        attempt = attempts[p["attempt_id"]]
        require(instant(attempt["attempted_at"]) <= capture, "early capture")
        if pid in items:
            sid = items[pid]["settlement_id"]
            require(capture <= instant(batches[sid]["reported_at"]), "early report")
            latest[sid] = max(latest.get(sid, capture), capture)
    for row in tables["refunds"]:
        pid = row["payment_id"]
        requested = instant(row["requested_at"])
        require(instant(payments[pid]["captured_at"]) <= requested, "early refund")
        if pid in items:
            sid = items[pid]["settlement_id"]
            require(requested <= instant(batches[sid]["reported_at"]), "post-report refund")
    for sid, batch in batches.items():
        require(instant(batch["due_at"]) == latest[sid] + timedelta(days=1), "wrong deadline")
        if sid in credits:
            require(instant(batch["reported_at"]) <= instant(credits[sid]["credited_at"]),
                    "early deposit")


def check_attempts(attempts, orders, gateways, payments):
    captured = {}
    for aid, attempt in attempts.items():
        oid = attempt["order_id"]
        require(oid in orders and attempt["gateway_id"] in gateways, "invalid attempt")
        require(attempt["status"] in ("captured", "failed", "initiated", "authorized"),
                "unknown attempt status")
        if attempt["status"] == "captured":
            require(oid not in captured, "multiple captures")
            captured[oid] = aid
    require(Counter(captured.values()) == Counter(p["attempt_id"] for p in payments.values()),
            "capture without matching attempt")



def refund_totals(refunds, payments):
    returned = Counter()
    for refund in refunds:
        pid, amount = refund["payment_id"], refund["amount"]
        require(pid in payments and type(amount) is int and amount > 0, "invalid refund")
        require(refund["status"] in ("failed", "pending", "succeeded"), "bad refund status")
        if refund["status"] == "succeeded":
            returned[pid] += amount
            require(returned[pid] <= payments[pid]["amount"], "excessive refund")

    return returned


def expected_cash(payments, attempts, orders, rules, items, batches, returned):
    totals = defaultdict(int)
    mismatches = []
    for pid, p in payments.items():
        a = attempts[p["attempt_id"]]
        order = orders[a["order_id"]]
        require(order["amount"] == p["amount"], "capture amount mismatch")
        if pid not in items:
            continue
        item = items[pid]
        sid = item["settlement_id"]
        batch = batches[sid]
        require(type(item["charged_fee"]) is int and item["charged_fee"] >= 0, "invalid fee")
        pair = (order["merchant_id"], a["gateway_id"])
        require((batch["merchant_id"], batch["gateway_id"]) == pair, "wrong settlement party")
        eligible = [r for r in rules.values()
                    if (r["merchant_id"], r["gateway_id"]) == pair
                    and datetime.fromisoformat(r["effective_from"])
                    <= datetime.fromisoformat(p["captured_at"])]
        require(eligible, "no effective rate")
        rule = max(eligible, key=lambda r: datetime.fromisoformat(r["effective_from"]))
        require(rule["rule_id"] == p["rule_id"], "wrong historical rate")
        expected_fee = fee(p["amount"], rule["rate_bps"])
        if expected_fee != item["charged_fee"]:
            mismatches.append(pid)
        totals[sid] += p["amount"] - expected_fee - returned[pid]

    return totals, mismatches


def duplicate_events(events, payments):
    seen, duplicates = {}, set()
    for event in events:
        eid, pid = event["event_id"], event["payment_id"]
        require(event["status"] == "captured" and pid in payments, "invalid gateway event")
        require(event["amount"] == payments[pid]["amount"], "gateway amount mismatch")
        if eid in seen:
            require(seen[eid] == event, "conflicting event")
            duplicates.add(eid)
        seen[eid] = event

    return sorted(duplicates)


def compare_credits(totals, batches, credits, as_of):
    cash = {}
    for sid, expected in totals.items():
        due = datetime.fromisoformat(batches[sid]["due_at"])
        credit = credits.get(sid)
        posted = datetime.fromisoformat(credit["credited_at"]) if credit else None
        if expected <= 0 and not credit:
            cash[sid] = [expected, None, None, "no_credit_due"]
        elif posted is None or posted > as_of:
            cash[sid] = [expected, None, None, "missing" if as_of > due else "pending"]
        else:
            actual = credit["amount"]
            require(type(actual) is int and actual > 0, "invalid credit")
            cash[sid] = [expected, actual, expected - actual, "late" if posted > due else "on_time"]
    return cash
