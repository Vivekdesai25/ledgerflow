"""Single-scope, bounded SQL reconciliation. All monetary columns are INR paise."""
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from generators.money import fee
from processing.export import digest, encoded
from reconciliation.inputs import COLUMNS, utc

SQL = Path(__file__).resolve().parents[1] / "sql/reconciliation"
OUTPUTS = {
    "payment_reconciliation": "payment_result",
    "settlement_reconciliation": "settlement_result",
    "reconciliation_exceptions": "exceptions",
    "reconciliation_control_totals": "totals",
}


def normalize(table, rows, scope):
    """Collapse redelivery, reject conflicting identities, keep highest revision."""
    columns = COLUMNS[table].split()
    versions = {}
    latest = {}
    if len(rows) > 1000:
        raise ValueError(f"{table} exceeds local limit")
    for raw in rows:
        if raw.get("source_scope", scope) != scope:
            raise ValueError("mixed source scopes")
        row = {}
        for name in columns:
            value = raw[name]
            if name in {"amount", "charged_fee", "rate_bps"}:
                if type(value) is not int or (name != "rate_bps" and value < int(name == "amount")):
                    raise ValueError(f"invalid integer {name}")
            elif not isinstance(value, str) or not value.strip():
                raise ValueError(f"missing {name}")
            elif name.endswith("_at") or name == "effective_from":
                value = utc(value)
            row[name] = value
        version = raw.get("version", 0)
        if type(version) is not int or version < 0:
            raise ValueError("invalid revision")
        if table != "payments" and version:
            raise ValueError("only payments support revisions")
        identity = tuple(row[k] for k in columns[:2 if table == "settlement_items" else 1])
        key = identity, version
        if key in versions:
            if versions[key] != row:
                raise ValueError(f"conflicting {table} identity")
            if latest[identity]["version"] == version:
                latest[identity]["duplicate"] = 1
            continue
        versions[key] = row
        if identity not in latest or version > latest[identity]["version"]:
            latest[identity] = dict(row, version=version, duplicate=0,
                                    record_id=raw.get("record_id"), run_id=raw.get("run_id"))
    return list(latest.values())


def stage(db, data, scope, cutoff):
    db.execute("CREATE TEMP TABLE params(as_of)")
    db.execute("INSERT INTO params VALUES (?)", (cutoff,))
    inputs = {}
    for table, names in COLUMNS.items():
        rows = inputs[table] = normalize(table, data[table], scope)
        fields = names.split() + ["version", "duplicate", "record_id", "run_id"]
        db.execute(f"CREATE TEMP TABLE {table} ({','.join(fields)})")
        db.executemany(f"INSERT INTO {table} VALUES ({','.join(':'+k for k in fields)})", rows)
    # Keep every sum and signed intermediate in SQLite's integer range.
    exposure = sum(r.get("amount", 0) + r.get("charged_fee", 0)
                   for rows in inputs.values() for r in rows)
    if exposure > (2**63 - 1) // 4:
        raise ValueError("scope exceeds local monetary limit")
    return inputs


def check(inputs, db, cutoff):
    """Recompute source controls outside SQL and fail closed on drift."""
    def require(ok, label):
        if not ok:
            raise ValueError("control failed: " + label)

    def index(rows, key):
        return {r[key]: r for r in rows}

    attempts = index(inputs["payment_attempts"], "attempt_id")
    orders = index(inputs["orders"], "order_id")
    eligible = {}
    for p in inputs["payments"]:
        if p["captured_at"] > cutoff:
            continue
        a = attempts.get(p["attempt_id"])
        require(a is not None, "missing attempt")
        if a["status"] == "captured":
            order = orders.get(a["order_id"])
            require(order and order["amount"] == p["amount"], "order amount")
            eligible[p["payment_id"]] = p
    payments = db.execute("SELECT * FROM payment_result").fetchall()
    batches = db.execute("SELECT * FROM settlement_result").fetchall()
    totals = dict(db.execute("SELECT * FROM totals").fetchone())
    require(len(payments) == len(eligible) == len({p["order_id"] for p in payments}), "unique captures")
    require(totals["gross"] == sum(p["amount"] for p in eligible.values()), "gross")
    for p in payments:
        payment = eligible[p["payment_id"]]
        rates = [r for r in inputs["merchant_fee_rules"] if r["merchant_id"] == p["merchant_id"]
                 and r["gateway_id"] == p["gateway_id"] and r["effective_from"] <= payment["captured_at"]]
        latest = max((r["effective_from"] for r in rates), default=None)
        rules = [r for r in rates if r["effective_from"] == latest]
        expected_fee = None
        if len(rules) == 1 and 0 <= rules[0]["rate_bps"] <= 10000:
            expected_fee = fee(payment["amount"], rules[0]["rate_bps"])
        require(p["expected_fee"] == expected_fee, "historical fee")
        returned = sum(r["amount"] for r in inputs["refunds"] if r["payment_id"] == p["payment_id"]
                       and r["status"] == "succeeded" and r["requested_at"] <= cutoff)
        require(p["refunded"] == returned, "refunds")
        if expected_fee is not None and not p["refund_issue"]:
            require(p["expected"] == payment["amount"] - returned - expected_fee, "net")
    if totals["expected"] is not None:
        require(totals["expected"] == totals["gross"]-totals["fees"]-totals["refunds"], "gross to net")
    credits = [r for r in inputs["bank_transactions"] if r["credited_at"] <= cutoff]
    require(totals["received"] == sum(c["amount"] for c in credits), "bank")
    require(len(batches) == sum(b["reported_at"] <= cutoff for b in inputs["settlements"]), "batches")
    outstanding = explained = confirmed = allocated = zero_net = 0
    for b in batches:
        members = [p for p in payments if p["settlement_id"] == b["settlement_id"]]
        cash = [r["amount"] for r in credits if r["settlement_id"] == b["settlement_id"]]
        require(b["actual"] == (cash[0] if len(cash) == 1 else None), "allocated cash")
        if len(cash) == 1:
            allocated += cash[0]
        if b["expected"] is not None:
            require(b["expected"] == sum(p["expected"] for p in members), "group net")
        valid_zero = (not cash and bool(members) and not b["bad_link"]
                      and all(p["status"] == "ASSIGNED" for p in members)
                      and sum(p["expected"] for p in members) == 0)
        require((b["status"] == "ZERO_NET") == valid_zero, "zero net classification")
        zero_net += valid_zero
        if not cash and b["expected"] is not None and b["expected"] >= 0:
            outstanding += b["expected"]
            require(b["outstanding"] == b["expected"] and b["difference"] is None, "outstanding")
        if len(cash) == 1 and b["expected"] is not None and b["expected"] >= 0:
            confirmed += b["expected"] - cash[0]
            explained += sum(p["charged_fee"]-p["expected_fee"] for p in members)
            require(b["difference"] == b["expected"]-cash[0], "confirmed cash")
            require(b["explained"] == sum(p["charged_fee"]-p["expected_fee"] for p in members)
                    and b["expected"]-b["actual"] == b["explained"]+b["unexplained"], "attribution")
    require(totals["zero_net"] == zero_net, "zero net count")
    require(totals["known_outstanding"] == outstanding and totals["allocated"] == allocated, "balances")
    require(totals["confirmed"] == confirmed and totals["explained"] == explained, "attributed cash")
    require(totals["confirmed"] == totals["explained"]+totals["unexplained"], "differences")
    return totals


def can_publish(db, scope, cutoff, inputs, lineage):
    """Compare whole snapshots under the same write lock as the pointer update."""
    current = db.execute("""SELECT as_of, inputs FROM current_runs
        JOIN reconciliation_runs USING (run_id) WHERE current_runs.scope=?""", (scope,)).fetchone()
    if current is None:
        return True
    if cutoff < current["as_of"]:
        return False

    previous = json.loads(current["inputs"])
    prior = previous.get("lineage", {})
    if prior.get("origin") != lineage.get("origin"):
        return False
    for source in ("payments", "bank"):
        if source in prior and lineage.get(source, -1) < prior[source]:
            return False

    # Missing keys are not tombstones. Equal revisions must agree on business fields.
    payments = {p["payment_id"]: p for p in inputs["payments"]}
    for old in normalize("payments", previous["payments"], scope):
        new = payments.get(old["payment_id"])
        if new is None or new["version"] < old["version"]:
            return False
        if new["version"] == old["version"] and any(
                old[k] != new[k] for k in COLUMNS["payments"].split()):
            return False

    # Unversioned support is append-only. A corrected order amount follows its
    # payment (checked independently against the order before publication).
    for table, names in COLUMNS.items():
        if table == "payments":
            continue
        fields = names.split()
        if table == "orders":
            fields.remove("amount")
        existing = normalize(table, previous[table], scope)
        incoming = {tuple(row[k] for k in fields) for row in inputs[table]}
        if any(tuple(row[k] for k in fields) not in incoming for row in existing):
            return False
    return True


def reconcile(path, scope, as_of, data):
    if not scope.strip():
        raise ValueError("missing scope")
    cutoff = utc(as_of)
    snapshot = {k: sorted(data[k], key=encoded) for k in COLUMNS}
    snapshot["lineage"] = data.get("lineage", {})
    for source in ("payments", "bank"):
        version = snapshot["lineage"].get(source, 0)
        if type(version) is not int or version < 0:
            raise ValueError("invalid snapshot revision")
    payload = encoded(snapshot)
    scripts = "\n".join(p.read_text() for p in sorted(SQL.glob("*.sql")))
    run = digest(encoded([scope, cutoff, digest(payload), digest(scripts.encode())]))
    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory = sqlite3.Row
        inputs = stage(db, snapshot, scope, cutoff)
        # executescript commits pending temp inserts before starting the publication transaction.
        db.executescript("BEGIN IMMEDIATE;\n" + scripts)
        totals = check(inputs, db, cutoff)
        db.execute("""CREATE TABLE IF NOT EXISTS reconciliation_runs(
            run_id TEXT PRIMARY KEY, scope TEXT, as_of TEXT, processed_at TEXT, inputs TEXT)""")
        db.execute("CREATE TABLE IF NOT EXISTS current_runs(scope TEXT PRIMARY KEY, run_id TEXT)")
        inserted = db.execute("INSERT OR IGNORE INTO reconciliation_runs VALUES (?,?,?,?,?)",
                              (run, scope, cutoff, datetime.now(UTC).isoformat(), payload.decode()))
        if inserted.rowcount:
            for name, result in OUTPUTS.items():
                db.execute(f"CREATE TABLE IF NOT EXISTS {name} AS SELECT ? AS run_id, * FROM {result} WHERE 0", (run,))
                if result == "totals":
                    # Pre-review databases retain NULL for the previously unmeasured count.
                    columns = db.execute(f"PRAGMA table_info({name})").fetchall()
                    if "zero_net" not in {c["name"] for c in columns}:
                        db.execute(f"ALTER TABLE {name} ADD COLUMN zero_net INTEGER")
                db.execute(f"INSERT INTO {name} SELECT ?, * FROM {result}", (run,))
            if can_publish(db, scope, cutoff, inputs, snapshot["lineage"]):
                db.execute("""INSERT INTO current_runs VALUES (?,?)
                    ON CONFLICT(scope) DO UPDATE SET run_id=excluded.run_id""", (scope, run))
        return run, totals
