# First investigation · where did ₹424.90 go?

## Beginner
An attempt is a try at paying. A capture actually collects money. A bank deposit can cover several captures. In the [fixture](../../generators/fixture.py), A0 fails before A1 succeeds. E4 arrives twice but records one capture. P8 and P9 together produce just one ₹1,465.50 credit.

| Default snapshot at 2027-01-03 UTC | INR |
|---|---:|
| Captured | 4,500.00 |
| Less expected fees at 2.30% | 103.50 |
| Less successful partial refund | 125.00 |
| Expected | 4,271.50 |
| Less missing S3 and excess S5 fee | 196.40 |
| Received | 4,075.10 |

S7 arrived late but is already in received cash. Counting it again would inflate the gap.

## Developer · reconcile the difference
The total gap is ₹424.90. Of that, ₹228.50 is expected fees plus the refund. Of the remaining ₹196.40, S3 accounts for ₹195.40 in expected cash with no observed deposit, and S5 is ₹1 short. [Business rules](../business.md) define gross fees, refund treatment and the credit deadline.

## Interview · what can we prove?
S5 has a measured shortfall. S3 has an outstanding balance. An absent bank row leaves the actual amount unknown. Treating both as measured losses would overstate what the evidence supports. See the [SQL explanation](important-sql-queries.md).

## M03 · What changed since last time?
A full load considers the entire supplied input. An incremental load handles another delivery or just database changes after a saved position. A watermark is that position. It is safe to advance only when the records or their rejection evidence are durable. Idempotency means that repeating the same delivery leaves the same financial result.

Consider a capture from Monday corrected on Friday. Monday is event time. Friday's database write supplies source change time. The batch receipt timestamp is ingestion time. The row classification timestamp is processing time. File exports have no reliable change timestamp. Two captures can share an event timestamp, and a later correction may still show Monday. A strict timestamp filter would miss rows. M03 uses a change sequence for payments and a checksum ledger for files.

A backfill deliberately reads history without moving the normal cursor. In [run 7](../ingestion.md) the balance gains ₹1,000 while the cursor stays at 4.

## M04 · Evidence and current facts
Bronze is a history of what arrived. Silver answers which version of a fact is current. A duplicate message still matters in Bronze because someone may need to explain why two deliveries produced one capture. The tested P1 correction replaces 100,000 paise with 100,100 in the current table. Adding both versions would overstate cash.

Parquet stores columns separately so a reader can request just the fields it needs. Delta adds a transaction log that identifies the committed set of data files at each table version. Readers can select a previous version while the files and log entries still exist.

## M05 · Three moments
Authorization reserves funds. Capture collects the money. Settlement groups captures for payment to the merchant. Reconciliation compares that batch to its bank credit. Store ₹1,000 as 100,000 paise. At 230 basis points, divide 100,000 × 230 by 10,000 for a 2,300 paise fee and ₹977 due. Round half up once per payment (34.5 paise becomes 35). Only successful pre-settlement refunds reduce net. See the [worked totals](../reconciliation.md).
