-- One row per reason at its own grain. Amounts stay on facts.
CREATE TEMP TABLE exceptions AS
SELECT payment_id, settlement_id, NULL AS bank_id, fee_issue AS reason FROM payment_result WHERE fee_issue IS NOT NULL
UNION ALL SELECT payment_id, settlement_id, NULL, refund_issue FROM payment_result WHERE refund_issue IS NOT NULL
UNION ALL SELECT payment_id, settlement_id, NULL, 'FEE_MISMATCH' FROM payment_result WHERE fee_difference<>0
UNION ALL SELECT payment_id, settlement_id, NULL, 'DUPLICATE_EVIDENCE' FROM payment_result WHERE duplicate
UNION ALL SELECT payment_id, NULL, NULL, 'MISSING_SETTLEMENT' FROM payment_result WHERE settlement_id IS NULL AND NOT bad_link
UNION ALL SELECT payment_id, settlement_id, NULL, 'INVALID_SETTLEMENT_MEMBERSHIP' FROM links WHERE invalid OR memberships<>1
UNION ALL SELECT payment_id, settlement_id, NULL, 'INVALID_SETTLEMENT_MEMBERSHIP' FROM settlement_items i
WHERE NOT EXISTS (SELECT 1 FROM settlements s WHERE s.settlement_id=i.settlement_id)
UNION ALL SELECT NULL, settlement_id, NULL, 'INVALID_SETTLEMENT_MEMBERSHIP' FROM settlement_result WHERE captures IS NULL
UNION ALL SELECT NULL, settlement_id, bank_id, status FROM settlement_result WHERE status IN ('PENDING','OVERDUE','AMOUNT_MISMATCH')
UNION ALL SELECT NULL, settlement_id, bank_id, 'LATE_CREDIT' FROM settlement_result WHERE late
UNION ALL SELECT NULL, settlement_id, NULL, 'UNSUPPORTED_DEBIT' FROM settlement_result WHERE expected<0
UNION ALL SELECT NULL, settlement_id, NULL, 'AMBIGUOUS_MATCH' FROM settlement_result WHERE credits>1
UNION ALL SELECT NULL, settlement_id, bank_id, 'DUPLICATE_EVIDENCE' FROM credits WHERE duplicate
UNION ALL SELECT NULL, c.settlement_id, c.bank_id, 'ORPHAN_BANK_CREDIT' FROM credits c
WHERE NOT EXISTS (SELECT 1 FROM batches b WHERE b.settlement_id=c.settlement_id)
UNION ALL SELECT r.payment_id, NULL, NULL, 'UNASSIGNED_REFUND' FROM refunds r
WHERE status='succeeded' AND requested_at <= (SELECT as_of FROM params)
AND NOT EXISTS (SELECT 1 FROM eligible e WHERE e.payment_id=r.payment_id);
