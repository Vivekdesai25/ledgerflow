"""Configurable, bounded M02 sample. One settlement per allocated capture."""
import random
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from generators.money import fee


@dataclass(frozen=True)
class Settings:
    start: date
    end: date
    customers: int
    merchants: int
    orders: int
    success: int
    refund: int
    partial: int
    duplicate: int
    delay: int
    missing_settlement: int
    missing_credit: int
    wrong_fee: int

    def __post_init__(self):
        if type(self.start) is not date or type(self.end) is not date or not (
            date(2000, 1, 1) <= self.start <= self.end <= date(2099, 12, 31)
        ):
            raise ValueError("use ordered TOML dates within 2000–2099")
        for name, maximum in (("orders", 100), ("merchants", 10), ("customers", 50)):
            value = getattr(self, name)
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError(f"{name} must be 1..{maximum}")
        for name in ("success", "refund", "partial", "duplicate", "delay",
                     "missing_settlement", "missing_credit", "wrong_fee"):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value <= 100:
                raise ValueError(f"{name} must be an integer percentage")


def sample(settings, seed):
    rng = random.Random(seed)
    tables = {k: [] for k in (
        "customers", "merchants", "payment_gateways", "merchant_fee_rules", "orders",
        "payment_attempts", "payments", "refunds", "settlements", "settlement_items",
        "bank_transactions",
    )}
    events = []

    def chance(percent):
        return rng.randrange(100) < percent

    def add(name, **row):
        tables[name].append(row)

    first = datetime.combine(settings.start, time(6), UTC)
    for n in range(1, settings.customers + 1):
        add("customers", customer_id=f"C{n}")
    add("payment_gateways", gateway_id="G1")
    for n in range(1, settings.merchants + 1):
        add("merchants", merchant_id=f"M{n}")
        add("merchant_fee_rules", rule_id=f"R{n}", merchant_id=f"M{n}", gateway_id="G1",
            effective_from=first.isoformat(), rate_bps=230)

    for n in range(1, settings.orders + 1):
        day = rng.randint(0, (settings.end - settings.start).days)
        capture = first + timedelta(days=day, minutes=n + 2)

        def stamp(minutes):
            return (capture + timedelta(minutes=minutes)).isoformat()

        merchant = rng.randint(1, settings.merchants)
        amount = rng.randint(10000, 500000)
        success = chance(settings.success)
        add("orders", order_id=f"O{n}", customer_id=f"C{rng.randint(1, settings.customers)}",
            merchant_id=f"M{merchant}", amount=amount, ordered_at=stamp(-2))
        add("payment_attempts", attempt_id=f"A{n}", order_id=f"O{n}", gateway_id="G1",
            status="captured" if success else "failed", attempted_at=stamp(-1))
        if not success:
            continue
        pid, sid = f"P{n}", f"S{n}"
        add("payments", payment_id=pid, attempt_id=f"A{n}", rule_id=f"R{merchant}",
            amount=amount, captured_at=stamp(0))
        event = dict(event_id=f"E{n}", payment_id=pid, amount=amount,
                     status="captured", occurred_at=stamp(0))
        events.append(event)
        if chance(settings.duplicate):
            events.append(event.copy())
        refund = 0
        if chance(settings.refund):
            refund = amount // 2 if chance(settings.partial) else amount
            add("refunds", refund_id=f"F{n}", payment_id=pid, amount=refund,
                status="succeeded", requested_at=stamp(10))
        if chance(settings.missing_settlement):
            continue
        charged = fee(amount, 230) + (100 if chance(settings.wrong_fee) else 0)
        add("settlements", settlement_id=sid, merchant_id=f"M{merchant}", gateway_id="G1",
            reported_at=stamp(60), due_at=stamp(1440))
        add("settlement_items", settlement_id=sid, payment_id=pid, charged_fee=charged)
        net = amount - refund - charged
        if net > 0 and not chance(settings.missing_credit):
            add("bank_transactions", bank_id=f"B{n}", settlement_id=sid, amount=net,
                credited_at=stamp(1500 if chance(settings.delay) else 600))
    return tables, events
