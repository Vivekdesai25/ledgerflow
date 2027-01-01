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
