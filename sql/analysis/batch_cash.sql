-- Aggregate each many-side before joining bank credits.
WITH returned AS (
    SELECT payment_id, sum(amount) AS refunded
    FROM source.refunds
    WHERE status = 'succeeded'
    GROUP BY payment_id
), batches AS (
    SELECT i.settlement_id,
           count(*) AS captures,
           sum(p.amount - coalesce(r.refunded, 0)
               - round(p.amount::numeric * f.rate_bps / 10000)) AS expected,
           sum(i.charged_fee - round(p.amount::numeric * f.rate_bps / 10000)) AS excess_fee
    FROM source.settlement_items i
    JOIN source.payments p USING (payment_id)
    JOIN source.merchant_fee_rules f USING (rule_id)
    LEFT JOIN returned r USING (payment_id)
    GROUP BY i.settlement_id
)
SELECT b.*, t.amount AS actual, b.expected - t.amount AS shortfall,
       t.credited_at > s.due_at AS late
FROM batches b
JOIN source.settlements s USING (settlement_id)
LEFT JOIN source.bank_transactions t USING (settlement_id)
ORDER BY b.settlement_id;
