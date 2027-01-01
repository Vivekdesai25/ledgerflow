"""Version-one source contracts and lossless file-level parsing."""
import csv
import io
import json
import re
import tomllib
from datetime import UTC, datetime
from pathlib import Path


def config(name, path=Path("config/sources.toml")):
    c = tomllib.loads(path.read_text())[name]
    if c["format"] not in {"json", "csv", "postgres"}:
        raise ValueError("unsupported format")
    if (c["format"] == "postgres") != (name == "payments"):
        raise ValueError("unsupported database source")
    if len({c["business"], c["event"], c["timestamp"], "amount"}) != 4:
        raise ValueError("distinct column mappings required")
    if not all(re.fullmatch("[a-z][a-z0-9_]*", key) for key in c["required"]):
        raise ValueError("invalid field name")
    db = c["format"] == "postgres"
    expected = ("change_log", "change_id") if db else ("checksum", "batch_id")
    keys = {c["business"], c["event"], c["timestamp"], "amount"}
    if db:
        keys.update(("changed_at", "attempt_id", "rule_id"))
    if c["statuses"]:
        keys.add("status")
    if (type(c["schema_version"]) is not int or c["schema_version"] != 1
            or c["destination"] != "ingestion.records"
            or (c["strategy"], c["watermark"]) != expected
            or sorted(c["required"]) != sorted(keys)
            or not isinstance(c["statuses"], list)
            or not all(isinstance(status, str) and status for status in c["statuses"])
            or (db and (c["event"], c["business"], c["timestamp"]) !=
                ("change_id", "payment_id", "captured_at"))):
        raise ValueError("unsupported source contract")
    return c


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("ambiguous JSON keys")
    return obj


def parse(raw, c):
    text = raw.decode("utf-8-sig")
    if c["format"] == "csv":
        reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        header = reader.fieldnames or []
        if sorted(header) not in (sorted(c["required"]), sorted(c["required"] + ["schema_version"])):
            raise ValueError("invalid header")
        return list(reader)
    # A fractional JSON amount must never become a rounded float.
    rows = json.loads(text, object_pairs_hook=unique_object, parse_float=lambda _: None,
                      parse_constant=lambda _: None)
    if not isinstance(rows, list):
        raise ValueError("expected array")
    return rows


def normalize(row, c):
    if not isinstance(row, dict) or None in row:
        raise ValueError("shape")
    if not all(k in row and row[k] is not None for k in c["required"] if k != "amount"):
        raise ValueError("missing_column")
    if set(row) - set(c["required"]) - {"schema_version"}:
        raise ValueError("shape")
    data = row.copy()
    if str(data.pop("schema_version", 1)) != str(c["schema_version"]):
        raise ValueError("schema_version")
    for k in c["required"]:
        if (k.endswith("_id") or k in (c["event"], c["business"])) and k != "change_id":
            if not isinstance(data[k], str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", data[k]):
                raise ValueError("identifier")
    if c["statuses"] and data["status"] not in c["statuses"]:
        raise ValueError("status")
    amount = data.get("amount")
    if c["format"] == "csv" and isinstance(amount, str) and re.fullmatch("[0-9]{1,19}", amount):
        amount = int(amount)
    if type(amount) is not int or not 0 < amount < 2**63:
        raise ValueError("amount")
    data["amount"] = amount
    try:
        stamp = datetime.fromisoformat(data[c["timestamp"]])
        if stamp.tzinfo is None:
            raise ValueError
        data[c["timestamp"]] = stamp.astimezone(UTC).isoformat()
    except (ValueError, TypeError, OverflowError):
        raise ValueError("timestamp") from None
    return data
