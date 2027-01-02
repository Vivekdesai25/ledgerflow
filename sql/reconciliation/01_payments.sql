-- One snapshot per connection. All instants canonical UTC, cutoff inclusive.
CREATE TEMP TABLE batches AS
SELECT * FROM settlements WHERE reported_at <= (SELECT as_of FROM params);

CREATE TEMP TABLE eligible AS
SELECT p.*, o.merchant_id, a.gateway_id, o.order_id,
       date(p.captured_at, '+330 minutes') AS business_day
FROM payments p
JOIN payment_attempts a USING (attempt_id)
JOIN orders o USING (order_id)
WHERE a.status = 'captured' AND p.captured_at <= (SELECT as_of FROM params);

CREATE TEMP TABLE fees AS
WITH candidates AS (
    SELECT e.*, f.rule_id AS candidate, f.rate_bps AS rate, f.effective_from,
           count(f.rule_id) OVER (PARTITION BY payment_id, effective_from) AS matches,
           row_number() OVER (PARTITION BY payment_id ORDER BY effective_from DESC, f.rule_id) AS priority
    FROM eligible e LEFT JOIN merchant_fee_rules f
      ON f.merchant_id=e.merchant_id AND f.gateway_id=e.gateway_id
     AND f.effective_from <= e.captured_at
)
SELECT *, CASE WHEN matches=1 THEN candidate END AS selected_rule_id,
       CASE WHEN matches=1 THEN rate END AS rate_bps,
       CASE WHEN matches=1 AND rate BETWEEN 0 AND 10000
            THEN (amount/10000)*rate + ((amount%10000)*rate+5000)/10000 END AS expected_fee
FROM candidates WHERE priority=1;

-- Never choose between distinct memberships. Retain every affected batch for review.
CREATE TEMP TABLE links AS
SELECT i.*, b.reported_at, b.due_at, count(*) OVER (PARTITION BY payment_id) AS memberships,
       (e.payment_id IS NULL OR b.merchant_id<>e.merchant_id OR b.gateway_id<>e.gateway_id
        OR b.reported_at<e.captured_at) AS invalid
FROM settlement_items i JOIN batches b USING (settlement_id)
LEFT JOIN eligible e USING (payment_id);

CREATE TEMP TABLE payment_result AS
WITH returns AS (
    SELECT payment_id, sum(amount) AS refunded, min(requested_at) AS first_refund,
           max(requested_at) AS last_refund
    FROM refunds WHERE status='succeeded' AND requested_at <= (SELECT as_of FROM params)
    GROUP BY payment_id
), amounts AS (
    SELECT f.payment_id, f.version, f.record_id, f.run_id AS ingestion_run, f.order_id,
           f.attempt_id, f.merchant_id, f.gateway_id, f.captured_at, f.business_day,
           f.amount AS gross, f.rule_id AS referenced_rule_id, selected_rule_id, rate_bps,
           expected_fee, l.settlement_id, l.charged_fee, l.charged_fee-expected_fee AS fee_difference,
           coalesce(r.refunded,0) AS refunded,
           CASE WHEN matches=0 THEN 'UNKNOWN_FEE_RULE'
                WHEN matches>1 THEN 'CONFLICTING_FEE_RULE'
                WHEN expected_fee IS NULL THEN 'INVALID_FEE_RATE'
                WHEN f.rule_id<>selected_rule_id THEN 'RULE_REFERENCE_MISMATCH' END AS fee_issue,
           CASE WHEN r.refunded>f.amount OR r.first_refund<f.captured_at THEN 'INVALID_REFUND'
                WHEN r.last_refund>l.reported_at THEN 'UNSUPPORTED_ADJUSTMENT' END AS refund_issue,
           EXISTS(SELECT 1 FROM links x WHERE x.payment_id=f.payment_id
                  AND (x.invalid OR x.memberships<>1)) AS bad_link,
           f.duplicate OR coalesce(l.duplicate,0)
             OR EXISTS(SELECT 1 FROM refunds d WHERE d.payment_id=f.payment_id AND d.duplicate
                       AND d.requested_at <= (SELECT as_of FROM params)) AS duplicate
    FROM fees f LEFT JOIN returns r USING (payment_id)
    LEFT JOIN links l ON l.payment_id=f.payment_id AND l.memberships=1 AND NOT l.invalid
)
SELECT *, CASE WHEN refund_issue IS NULL THEN gross-expected_fee-refunded END AS expected,
       CASE WHEN bad_link OR fee_issue IS NOT NULL OR refund_issue IS NOT NULL THEN 'REQUIRES_REVIEW'
            WHEN settlement_id IS NULL THEN 'MISSING_SETTLEMENT' ELSE 'ASSIGNED' END AS status
FROM amounts;
