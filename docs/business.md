# What should have reached the bank?

A merchant needs gross collections, refunds, fees, pending balances and unexplained differences by gateway and business day. An investigator must trace each exception to source IDs and eventually a pipeline run. Track merchant discrepancy rates with distinct affected captures over eligible captures. Report batch exceptions separately when attribution is uncertain.

## Initial synthetic contract
- INR only. Store integer paise. A basis point is 1/10,000. Round the fee half up once per capture on gross using the merchant and gateway rule effective at capture. Append new rates and retain the selected rule ID. No tax, holidays, FX or chargebacks.
- An order may have retries. An attempt starts initiated, then fails or is authorized. Authorization may fail or be captured once for the full order. Only a capture collects money. Settlement is a subsequent batch, independent of authorization.
- Subtract successful pre-settlement refunds once. Several partial refunds can reach the captured total, never exceed it. Failed refunds have no effect. Later adjustments and net debit batches need a separate future flow.
- Store instants as timestamptz, use UTC for exchange and Asia/Kolkata for reporting. In these examples the credit is due by the same local time next calendar day after capture. A batch uses its latest capture deadline. A missing credit for a positive net at or before deadline means pending, missing after means overdue. A posted credit after the deadline is late.
- A valid zero-net batch needs no deposit. Without a credit it is ZERO_NET at any deadline. Actual and difference remain unknown, outstanding is zero. A positive credit against zero due is an overpayment. Invalid membership, unknown amounts and unsupported debits require review first.
- Only a [fresh snapshot](reconciliation.md#current-and-historical-results) can replace current balances. Keep older and partially stale results available for investigation.
- Match exact settlement references only. Each capture belongs to at most one batch. Sum expected net per batch before joining its single bank credit. Compare expected minus actual in paise with zero tolerance. A missing credit has unknown difference. A wrong fee can explain a difference and must never be added to it again.
- Example at 230 basis points on ₹1,000 gives ₹23 fee and ₹977 due. A ₹900 credit leaves ₹77 short. Repeated event IDs are delivery issues, never extra collections. Quarantine conflicting IDs and ambiguous references in later ingestion.

## Acceptance
The small suite must distinguish failure from capture, catch duplicate delivery, wrong fees, missing and late cash, handle partial refunds and count one shared credit only once. Subsequent releases must demonstrate replay without drift, schema rejection, recoverable interruption and traceable historical restatement.
