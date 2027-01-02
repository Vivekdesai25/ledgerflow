# Presenting LedgerFlow
These are rehearsal targets for M01–M05. Describe unverified components as work in progress. The longer versions include live demonstrations. Use the [commands](commands-cheatsheet.md) and open the [ER diagram](../source.md) before starting.

## 30 seconds · elevator pitch
“I built a way to explain why a merchant’s bank deposit can be smaller than the payments customers made. In my synthetic example, the merchant collected ₹4,500. After fees and a refund, ₹196.40 still needed explaining. I traced that to a missing deposit and a one-rupee overcharge. I can replay corrections and show the merchant how the balance changed.”

## 2 minutes · recruiter explanation
“Imagine you run an online store. Customers paid ₹4,500, but your bank shows ₹4,075.10. Where did the rest go? That question is the starting point for LedgerFlow.

“I built a small financial system with synthetic data so I could control what went wrong and check whether I could explain it. I included a failed payment followed by a successful retry, a repeated message from a payment provider, and a bank deposit covering two different purchases.

“The tricky part was deciding what to count. If the same payment message comes in twice, sales shouldn’t double. And if two purchases share a deposit, the merchant still got paid only once.

“In this example, the expected fees were ₹103.50 and a customer got ₹125 back. That left ₹196.40 to investigate. I found a settlement worth ₹195.40 with no matching bank credit. Another deposit was one rupee short because the provider charged too much. I also found a late deposit that had already arrived, so it didn’t belong in the outstanding balance.

“I wrote down the expected answers separately and compared them with Python and PostgreSQL results. I also tested whether the database would reject invalid records. The working version runs locally on small snapshots. I can replay an interrupted load. I also read an earlier payment snapshot with Delta time travel and verified that the correction changed the current balance only once. I can still pull up the earlier explanation.”

## 5 minutes · technical explanation
Use the two-minute explanation above, then spend about a minute on each demonstration.

*During the technical demo, open the [current results](important-sql-queries.md#m05--inspect-one-run).* “S1 went from a match to a 98-paise shortfall. The capture rose by one rupee and the fee rose by two paise. That’s why I keep the original and corrected calculations side by side.”

### Minutes 2–3 · transaction lifecycle
*Show the attempt and capture rows in the [seed output](../../generators/fixture.py). Point to A0, A1 and P1.*

“Here’s the difference between trying to pay and actually paying. A0 fails. A1 succeeds for the same order. Only P1 contributes to cash collected. The database allows retries but has a unique index for captured attempts per order. That works because this model assumes one full capture. A business that accepts split payments would need a different rule.”

### Minutes 3–4 · walk through the arithmetic
*Open the [query](../../sql/analysis/batch_cash.sql). Trace P6, then point to the final join.*

“I calculate the fee on the original ₹500. At 2.3 percent that’s ₹11.50. The refund is ₹125, leaving ₹363.50. I total successful returns first so a second refund won’t repeat the payment. Then I group by settlement. That’s why the same query can also handle P8 and P9 sharing one credit.”

### Minutes 4–5 · show the evidence
*Run the Python suite, show the S3 and S5 [expected rows](../../tests/fixtures/expected.json), then run the PostgreSQL check if available.*

“The amount for S3 is unknown because there’s no bank row. For S5 I have both amounts and can measure the difference. I check those outcomes against a hand-written example. I also try invalid writes. If PostgreSQL accepts a second allocation of the same payment, my test fails. In a separate ingestion demo, I interrupt a two-row load. Both rows roll back, and the retry adds them once. It doesn’t tell me how the system would perform at scale.”

## 10 minutes · architecture walkthrough
Deliver the five-minute version, then use these five one-minute stops. Pause at each stop to show the evidence.

### Minutes 5–6 · trace the two paths
*Follow the [implemented diagram](architecture-explained.md) from left to right.*

“The generator gives me table rows and gateway messages. Python sees both. PostgreSQL gets the table rows through COPY. The bank CSV and gateway JSON are available as exports. A separate loader records the original JSON and bank CSV deliveries and checks their contents for repeats. That distinction matters because a successful database load tells me nothing about whether a file arrived twice.”

### Minutes 6–7 · explain historical rates
*Show merchant_fee_rules in the [migration](../../sql/migrations/001_source.sql) and test_historical_rate in the [tests](../../tests/test_source.py).*

“Suppose the gateway increases its rate tomorrow. Yesterday’s payment should still reconcile at yesterday’s rate. I store the rule ID on the capture and check the effective date for that merchant and gateway. The test introduces a future rate and verifies the old amount. Then it deliberately assigns the wrong rule and expects rejection.”

### Minutes 7–8 · investigate timing
*Run [exercise 2](hands-on-exercises.md). Ask the listener what should happen at the exact deadline.*

“At 06:07 the credit is still pending. A minute later it’s overdue. At 07:00 the deposit becomes visible. The money is there, but it arrived late. I preserve both facts. The Spark design ranks revisions by change ID, independently of when a bank credit appeared. This example moves the cutoff only for bank credits. Reconstructing everything that was known at an earlier point would also require the arrival history of the other sources.”

### Minutes 8–9 · expose a blind spot
*Run exercise 3 and show the two IDs.*

“Here I have 33 captures and only 31 allocations. P3 and P27 never appear in the batch query because there’s no settlement item to start from. The Python check compares the two sets of IDs. That’s why I need to ask two different questions. Did every payment reach a batch? And did every batch that was owed money reach the bank?”

### Minutes 9–10 · finish with limits and next steps
*Show the [integration script](../../scripts/check_postgres.sh) and [roadmap](../../PROGRESS.md).*

“I run the SQL checks in a temporary container with no exposed ports. The default case checks each batch. The larger sample checks counts and total credits. I’d want more independent checks before drawing conclusions about other cases.

“In the seven-run demo I can trace every attempt. Recovery moves the cursor from three to four. The historical load adds a sixth capture without moving it again. The processing layer kept 26 Bronze rows. I traced two rejects, one duplicate and a superseded payment to explain why only 22 current facts remained. Silver uses a version guard so a late revision cannot replace a newer payment. Each Delta table commits independently, which is why the group needs its own completion marker. What I can demonstrate today is the path from synthetic payments to an explained bank balance.”

*Close the architecture walkthrough with P10.* “I used Spark to read the exact payment version and checked it against the operational snapshot. The backfill exposed a gap in the fee history. I can show you the known subtotal, but I can’t honestly give you a complete expected balance. The result tables and the pointer to the current run commit together in SQLite. That guarantee starts after the Silver reads.”
