# Understand the settlement query
Read [batch_cash.sql](../../sql/analysis/batch_cash.sql) as three steps. Grain means what one row represents.

## 1. One refund total per payment
```sql
SELECT payment_id, sum(amount) AS refunded
FROM source.refunds
WHERE status = 'succeeded'
GROUP BY payment_id
```
This is the returned common table expression, a named intermediate query. The default input produces P6 with 12,500 paise. Joining individual refunds directly would repeat the capture when several refunds succeed.

## 2. One expected amount per settlement
The batches query joins allocations to captures and rates. It uses this fee expression per payment.

```sql
round(p.amount::numeric * f.rate_bps / 10000)
```

Casting before multiplication preserves fractional paise until rounding. Missing refund totals become zero through COALESCE. Grouping by settlement_id combines P8 and P9 into S8 with 146,550 paise expected. S5 has 100 paise of excess fee. That explains its 100-paise shortfall, so do not add the two numbers.

## 3. Compare each batch with its bank row
```sql
LEFT JOIN source.bank_transactions t USING (settlement_id)
```

This keeps S3 with expected 19,540 and NULL for actual, shortfall and late. An inner join would hide it. S7 has late=true and a zero shortfall. SQL compares stored timestamps. The [Python checker](../../generators/checks.py) additionally handles a cutoff.

**Interview limit** · The query starts from allocations. A capture without an allocation cannot appear. Try [exercise 3](hands-on-exercises.md) to see why a separate coverage check matters.

## M03 · Reconcile the loader
[inspect.sql](../../sql/ingestion/inspect.sql) ranks attempts with row_number partitioned by source and scope. Ordering by run_id descending puts the newest attempt first even when timestamps tie. Filtered counts separate repeated files from duplicate events. The final HAVING query should return zero rows. It compares successful run counts with actual row decisions.

```sql
SELECT source, scope, count(*) AS facts,
       sum((payload->>'amount')::bigint) AS paise
FROM ingestion.current_records
GROUP BY source, scope;
```

The demo gateway scope has six facts worth 340,000 paise. The view selects the highest accepted version of each business key. Summing every payment version would count corrections twice. Keep bank and gateway totals separate.

For rejects, join records to runs on run_id and batches on batch_id. Inspect reason, row_no and checksum before opening the original evidence. Inspect historical rejects even after a corrected delivery succeeds.

## M04 · Inspect the decision plan
Spark SQL examples for a retained demo root. Replace ROOT with its absolute path. Use a session with Delta extensions and a version from the actual history.

```sql
SELECT source, outcome, action, count(*) AS rows
FROM parquet.`ROOT/quality/*`
GROUP BY source, outcome, action;

DESCRIBE HISTORY delta.`ROOT/silver/payments_current`;

SELECT count(*) AS payments, sum(amount) AS paise
FROM delta.`ROOT/silver/payments_current` VERSION AS OF 1;
```

The [MERGE](../../processing/runner.py) joins source, scope and business ID. A matched payment changes only when its source version increases. Delta version numbers identify table transactions. Payment change IDs identify upstream events. They are different sequences.

## M05 · Inspect one run
Run this against the retained SQLite file using the [commands guide](commands-cheatsheet.md). The current pointer prevents historical restatements from multiplying cash.

```sql
SELECT settlement_id, status, expected, actual, difference, explained, unexplained
FROM settlement_reconciliation JOIN current_runs USING (run_id)
WHERE scope='operational' ORDER BY settlement_id;
```

Expect S1 to show 97,798 due and 97,700 received. S3 has null actual and difference. To trace P10, join reconciliation_exceptions to current_runs by run_id and filter payment_id='P10'.

[Payment SQL](../../sql/reconciliation/01_payments.sql) uses `f.effective_from <= e.captured_at` with merchant and gateway equality. A descending window finds the newest start. A second window counts simultaneous candidates before selecting a row. [Bank matching](../../sql/reconciliation/02_matching.sql) aggregates each side first. Joining P8’s two refund rows directly to S8 would repeat its gross and the shared credit.
