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

## Reading the diagram
Read each line from parent to child. The two bars on the left mean each child points to exactly one parent. On the right, a circle allows zero, a bar means one and a fork means many. An order can have several attempts. An attempt can have at most one payment. The allocation table lets a batch group several payments while keeping each payment in at most one batch. A batch may still lack a bank row.

A primary key identifies one row. Each foreign key below targets the same-named primary key in its parent table. For example, settlement_items.payment_id points to payments.payment_id. The composite allocation key identifies the pair, while the separate unique payment_id also prevents assigning that capture to a second batch.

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

## Precision and constraints
Store INR as whole paise in signed 64-bit bigint. One rupee is 100 paise. Rates use integer basis points, so 230 means 2.30%. The [Python fee](../generators/money.py) adds 5,000 before integer division by 10,000 for nonnegative half-up rounding. [SQL](../sql/analysis/batch_cash.sql) casts to numeric before multiplication to preserve precision and avoid bigint product overflow. At 500 paise, 11.5 paise rounds to 12. Round each capture before summing. Store instants with time zones, exchange UTC and use Asia/Kolkata for business dates.

## Why 19 indexes?
PostgreSQL creates 11 primary-key indexes and four unique-constraint indexes. The latter enforce one rate per merchant, gateway and effective instant, one payment per attempt, one allocation per payment and one deposit per batch. The rate key also supports historical lookups. Migration 001 defines four more indexes.

| Index | Key and purpose |
|---|---|
| attempts_by_order | order_id, attempted_at for the retry history |
| one_capture_per_order | Unique order_id only where status is captured. Failed retries remain legal. |
| payments_by_capture | captured_at, payment_id for deterministic ordering when timestamps tie |
| refunds_by_payment | payment_id, requested_at for chronological return review |

Indexes cost storage and work on writes. These choices reflect intended access paths. No speedup was measured. A capture timestamp alone cannot identify later edits.

SQL enforces positive amounts, nonnegative fees, allowed status values, keys and uniqueness. The [snapshot checker](../generators/checks.py) additionally checks capture status and amount, party agreement, rate selection, cumulative refunds and allocation coverage. The source stores current states, not transition history. Refund completion times, post-settlement adjustments, split deposits, unmatched bank rows, concurrent writes and transitions need further controls. Raw file intake will retain unknown references outside these tables.

Gateway JSON carries event_id, payment_id, amount, status and occurred_at (original ISO string). Event IDs may repeat in delivery order. Bank CSV uses the bank table columns. Settlement JSON contains the two batch tables. Seed COPY blocks use explicit columns. Default timestamps use UTC with a common offset and format.

## Configurable mode
[Settings](../config/sample.toml) feed the [sample generator](../generators/sample.py). Use inclusive dates in 2000–2099, 1–100 orders, 1–50 customers and 1–10 merchants. The worst case is 971 rows including gateway deliveries. Rates are integer probabilities from 0 to 100. Small samples can differ from the requested percentages.

Each order has one attempt. Each capture can generate a duplicate message and a refund. Partial refunds return half the amount rounded down to paise. A missing settlement omits the allocation and batch. Otherwise a single-capture batch can charge an extra 100 paise. Positive proceeds can have a missing bank credit or a delayed posting. A full refund leaves a fee payable, so the sample emits no inbound deposit. The checker labels this no_credit_due. Actual fee collection for negative batches is outside M02. The fixed nine-order fixture remains the grouped settlement and retry example.

## M04 data dictionary
| Dataset | Grain and important columns |
|---|---|
| inputs and bronze | One detail per origin, run_id and row_no. input_id identifies a run, record_id a row. checksum and evidence locate bytes. payload is nullable parsed JSON text. schema_version is the source contract, version the source revision. outcome and reason retain the ingestion decision. |
| quality and quarantine | Per Bronze row, action describes the decision. Stage and error identify rejection owner and cause. transformed_at is Spark processing time. Quarantine contains the rejected subset. |
| silver | Current fact per source, scope and business_id. event_id links the source event, amount is BIGINT paise, event_time a UTC timestamp and fingerprint the normalized financial content. Payment images also retain changed_at, rule_id and attempt_id. record_id links to Bronze and its receipt timestamps. |

See [table names and revision rules](lakehouse.md) for the separation of captures, credits and payment images.
