CREATE TEMP TABLE totals AS
WITH collections AS (
    SELECT count(*) AS captures, coalesce(sum(gross),0) AS gross,
           coalesce(sum(refunded),0) AS refunds,
           CASE WHEN count(expected_fee)=count(*) THEN coalesce(sum(expected_fee),0) END AS fees,
           CASE WHEN count(expected)=count(*) THEN coalesce(sum(expected),0) END AS expected,
           count(*)-count(expected) AS unknown_payments,
           count(*)-count(settlement_id) AS unassigned,
           coalesce(sum(expected) FILTER (WHERE settlement_id IS NULL),0) AS known_unassigned,
           coalesce(sum(expected),0) AS known_net, coalesce(sum(expected_fee),0) AS known_fees
    FROM payment_result
), cash AS (
    SELECT count(*) AS settlements, coalesce(sum(status='MATCHED'),0) AS matched,
           coalesce(sum(outstanding) FILTER (WHERE status='PENDING'),0) AS pending,
           coalesce(sum(outstanding) FILTER (WHERE status='OVERDUE'),0) AS overdue,
           coalesce(sum(outstanding),0) AS known_outstanding,
           coalesce(sum(actual),0) AS allocated,
           count(difference) AS compared,
           coalesce(sum(difference) FILTER (WHERE difference>0),0) AS shortfalls,
           coalesce(sum(-difference) FILTER (WHERE difference<0),0) AS overpayments,
           coalesce(sum(difference),0) AS confirmed,
           coalesce(sum(explained),0) AS explained,
           coalesce(sum(unexplained),0) AS unexplained
    FROM settlement_result
), bank AS (SELECT coalesce(sum(amount),0) AS received FROM credits)
SELECT *, received-allocated AS unallocated_cash,
       (SELECT count(*) FROM exceptions WHERE reason NOT IN ('PENDING','LATE_CREDIT','DUPLICATE_EVIDENCE')) AS review_flags,
       (SELECT count(*) FROM settlement_result WHERE status='ZERO_NET') AS zero_net
FROM collections CROSS JOIN cash CROSS JOIN bank;
