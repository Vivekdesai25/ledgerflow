CREATE TEMP TABLE credits AS
SELECT * FROM bank_transactions WHERE credited_at <= (SELECT as_of FROM params);

CREATE TEMP TABLE settlement_result AS
WITH members AS (
    SELECT l.settlement_id, count(*) AS captures,
           max(l.invalid OR l.memberships<>1) AS invalid_membership,
           max(p.status='REQUIRES_REVIEW') AS review,
           CASE WHEN count(p.expected)=count(*) THEN sum(p.expected) END AS expected,
           CASE WHEN count(p.fee_difference)=count(*) THEN sum(p.fee_difference) END AS fee_delta
    FROM links l LEFT JOIN payment_result p
      ON p.payment_id=l.payment_id AND p.settlement_id=l.settlement_id
    GROUP BY l.settlement_id
), deposits AS (
    SELECT settlement_id, count(*) AS credit_count, max(duplicate) AS duplicate,
           CASE WHEN count(*)=1 THEN max(bank_id) END AS bank_id,
           CASE WHEN count(*)=1 THEN max(record_id) END AS record_id,
           CASE WHEN count(*)=1 THEN max(credited_at) END AS credited_at,
           CASE WHEN count(*)=1 THEN max(amount) END AS actual
    FROM credits GROUP BY settlement_id
), comparison AS (
    SELECT b.settlement_id, b.merchant_id, b.gateway_id, b.reported_at, b.due_at,
           m.captures, m.expected, coalesce(m.invalid_membership,1) AS bad_link,
           d.bank_id, d.record_id, d.credited_at, d.actual, coalesce(d.credit_count,0) AS credits,
           d.duplicate, d.credited_at>b.due_at AS late,
           CASE WHEN m.expected>=0 THEN m.expected-d.actual END AS difference,
           CASE WHEN m.expected>=0 AND d.actual IS NOT NULL THEN m.fee_delta END AS explained,
           CASE WHEN m.captures IS NULL OR m.review OR m.invalid_membership OR m.expected IS NULL OR m.expected<0
                          OR d.credit_count>1 THEN 'REQUIRES_REVIEW'
                WHEN m.expected=0 AND d.actual IS NULL THEN 'ZERO_NET'
                WHEN d.actual IS NULL AND b.due_at >= (SELECT as_of FROM params) THEN 'PENDING'
                WHEN d.actual IS NULL THEN 'OVERDUE'
                WHEN d.actual=m.expected THEN 'MATCHED' ELSE 'AMOUNT_MISMATCH' END AS status
    FROM batches b LEFT JOIN members m USING (settlement_id)
    LEFT JOIN deposits d USING (settlement_id)
)
SELECT *, difference-explained AS unexplained,
       CASE WHEN credits=0 AND expected>=0 THEN expected END AS outstanding
FROM comparison;
