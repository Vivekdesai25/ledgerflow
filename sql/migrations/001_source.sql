-- Apply once to a fresh development database.
BEGIN;
CREATE SCHEMA source;
SET LOCAL search_path = source;

CREATE TABLE customers (customer_id text PRIMARY KEY);
CREATE TABLE merchants (merchant_id text PRIMARY KEY);
CREATE TABLE payment_gateways (gateway_id text PRIMARY KEY);

CREATE TABLE merchant_fee_rules (
    rule_id text PRIMARY KEY,
    merchant_id text NOT NULL REFERENCES merchants,
    gateway_id text NOT NULL REFERENCES payment_gateways,
    effective_from timestamptz NOT NULL,
    rate_bps integer NOT NULL CHECK (rate_bps BETWEEN 0 AND 10000),
    UNIQUE (merchant_id, gateway_id, effective_from)
);

CREATE TABLE orders (
    order_id text PRIMARY KEY,
    customer_id text NOT NULL REFERENCES customers,
    merchant_id text NOT NULL REFERENCES merchants,
    amount bigint NOT NULL CHECK (amount > 0),
    ordered_at timestamptz NOT NULL
);

CREATE TABLE payment_attempts (
    attempt_id text PRIMARY KEY,
    order_id text NOT NULL REFERENCES orders,
    gateway_id text NOT NULL REFERENCES payment_gateways,
    status text NOT NULL CHECK (status IN ('initiated','authorized','failed','captured')),
    attempted_at timestamptz NOT NULL
);
CREATE INDEX attempts_by_order ON payment_attempts (order_id, attempted_at);
CREATE UNIQUE INDEX one_capture_per_order ON payment_attempts (order_id) WHERE status = 'captured';

CREATE TABLE payments (
    payment_id text PRIMARY KEY,
    attempt_id text NOT NULL UNIQUE REFERENCES payment_attempts,
    rule_id text NOT NULL REFERENCES merchant_fee_rules,
    amount bigint NOT NULL CHECK (amount > 0),
    captured_at timestamptz NOT NULL
);
CREATE INDEX payments_by_capture ON payments (captured_at, payment_id);

CREATE TABLE refunds (
    refund_id text PRIMARY KEY,
    payment_id text NOT NULL REFERENCES payments,
    amount bigint NOT NULL CHECK (amount > 0),
    status text NOT NULL CHECK (status IN ('pending','failed','succeeded')),
    requested_at timestamptz NOT NULL
);
CREATE INDEX refunds_by_payment ON refunds (payment_id, requested_at);

CREATE TABLE settlements (
    settlement_id text PRIMARY KEY,
    merchant_id text NOT NULL REFERENCES merchants,
    gateway_id text NOT NULL REFERENCES payment_gateways,
    reported_at timestamptz NOT NULL,
    due_at timestamptz NOT NULL
);

CREATE TABLE settlement_items (
    settlement_id text NOT NULL REFERENCES settlements,
    payment_id text NOT NULL UNIQUE REFERENCES payments,
    charged_fee bigint NOT NULL CHECK (charged_fee >= 0),
    PRIMARY KEY (settlement_id, payment_id)
);

CREATE TABLE bank_transactions (
    bank_id text PRIMARY KEY,
    settlement_id text NOT NULL UNIQUE REFERENCES settlements,
    amount bigint NOT NULL CHECK (amount > 0),
    credited_at timestamptz NOT NULL
);
COMMIT;
