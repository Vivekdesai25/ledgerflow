# Source dictionary · migration 001
[PostgreSQL DDL](../sql/migrations/001_source.sql) · [business assumptions](business.md)

```mermaid
erDiagram
    customers ||--o{ orders : places
    merchants ||--o{ orders : sells
    merchants ||--o{ merchant_fee_rules : negotiates
    payment_gateways ||--o{ merchant_fee_rules : prices
    orders ||--o{ payment_attempts : retries
    payment_gateways ||--o{ payment_attempts : handles
    payment_attempts ||--o| payments : captures
    merchant_fee_rules ||--o{ payments : prices
    payments ||--o{ refunds : returns
    merchants ||--o{ settlements : receives
    payment_gateways ||--o{ settlements : reports
    payments ||--o| settlement_items : allocated
    settlements ||--|{ settlement_items : groups
    settlements ||--o| bank_transactions : credited
```

All columns are required. IDs are synthetic text. Each reference is a foreign key to the corresponding entity. Amounts and charged fees are bigint paise. All time fields are timestamptz. The diagram shows intended populated batches. SQL alone permits empty headers.

| Table and grain | Primary key | References | Other columns |
|---|---|---|---|
| customers, one buyer | customer_id | — | ID only for privacy |
| merchants, one seller | merchant_id | — | ID only |
| payment_gateways, one processor | gateway_id | — | ID only |
| merchant_fee_rules, one rate version per pair | rule_id | merchant_id, gateway_id | effective_from inclusive until next version, rate_bps integer 0–10000 |
| orders, one checkout | order_id | customer_id, merchant_id | amount due, ordered_at creation |
| payment_attempts, one try | attempt_id | order_id, gateway_id | status text lifecycle snapshot, attempted_at start |
| payments, one full capture | payment_id | attempt_id unique, rule_id | amount collected, captured_at posting |
| refunds, one requested return | refund_id | payment_id | amount requested, requested_at submission, status text pending/failed/succeeded |
| settlements, one processor batch | settlement_id | merchant_id, gateway_id | reported_at issue, due_at bank deadline |
| settlement_items, one capture allocation | settlement_id + payment_id | both key fields, payment_id unique | charged_fee reported by gateway |
| bank_transactions, one matched inbound deposit | bank_id | settlement_id unique | amount credited, credited_at posting |

The unique rate index supports effective-date lookup. Attempt and refund indexes help inspect histories. The partial unique index limits captured attempts per order. Capture time plus ID provides stable ordering for equal timestamps. Incremental updates will need a separate change cursor.

SQL enforces positive amounts, nonnegative fees, allowed status values, keys and uniqueness. The [snapshot checker](../generators/checks.py) additionally checks capture status and amount, party agreement, rate selection, cumulative refunds and allocation coverage. The source stores current states, not transition history. Refund completion times, post-settlement adjustments, split deposits, unmatched bank rows, concurrent writes and transitions need further controls. Raw file intake will retain unknown references outside these tables.

Gateway JSON carries event_id, payment_id, amount, status and occurred_at (original ISO string). Event IDs may repeat in delivery order. Bank CSV uses the bank table columns. Settlement JSON contains the two batch tables. Seed COPY blocks use explicit columns. Default timestamps use UTC with a common offset and format.

## Configurable mode
[Settings](../config/sample.toml) feed the [sample generator](../generators/sample.py). Use inclusive dates in 2000–2099, 1–100 orders, 1–50 customers and 1–10 merchants. The worst case is 971 rows including gateway deliveries. Rates are integer probabilities from 0 to 100. Small samples can differ from the requested percentages.

Each order has one attempt. Each capture can generate a duplicate message and a refund. Partial refunds return half the amount rounded down to paise. A missing settlement omits the allocation and batch. Otherwise a single-capture batch can charge an extra 100 paise. Positive proceeds can have a missing bank credit or a delayed posting. A full refund leaves a fee payable, so the sample emits no inbound deposit. The checker labels this no_credit_due. Actual fee collection for negative batches is outside M02. The fixed nine-order fixture remains the grouped settlement and retry example.
