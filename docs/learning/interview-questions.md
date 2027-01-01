# Interview practice
Answer aloud first, then compare with these model answers.

**Why can nine gateway deliveries represent eight captures?**
E4 was delivered twice. I keep the evidence and count money from captured payments. I check payload equality because an ID collision with different content needs investigation.

**How did you avoid double-counting S8?**
I summed successful refunds by payment and net payments by settlement. Only then did I join the bank credit. Using DISTINCT on amounts could accidentally collapse equal deposits from unrelated batches. [SQL reasoning](important-sql-queries.md)

**How do you reproduce a fee after a price change?**
Each capture references a rule. The checker looks up the latest eligible merchant and gateway rate at capture time and checks that reference. The SQL calculation trusts the stored rule. Editing old rules would undermine reproducibility, so the design calls for new versions.

**Why use two kinds of tests?**
Python tests check timing, amounts and source relationships quickly. PostgreSQL tests exercise the actual migration, COPY format, constraints and SQL joins. Hand-written expectations prevent the generator from grading its own output. [Code path](code-walkthrough.md)

**What would you improve before using this for live money?**
I would add controls for concurrent refunds, incomplete files, late corrections and replay. The current checker operates on small snapshots. It does not establish production throughput or crash recovery.

**How does the database distinguish retries from double captures?**
One order may have multiple tries but only one successful full capture. A partial unique index on order_id for captured attempts allows the A0 failure and A1 success together. It would need revisiting for split payments.

**Why does settlement_items need a unique payment ID as well as a composite key?**
The pair prevents repeating the same payment within the same batch. The payment-only constraint also blocks moving a copy into a different batch. The [negative SQL tests](../../tests/constraints.sql) try exactly that with P8.

**Why round per capture before adding fees?**
At 230 basis points two 500-paise payments each incur 12 paise after rounding. Pricing their combined 1,000 paise once yields 23 paise. The contract charges per capture, so 24 is correct. [Precision rules](../source.md)

**How do you distinguish a missing settlement from a missing credit?**
I check allocation coverage first. P3 and P27 in the configurable sample lack allocations. In the fixed fixture S3 exists but has no deposit. A left join from batches finds the second problem only.

**What does the CI job prove?**
The configured job compiles Python files and runs the local unit suite, including exports in both modes. A syntax pass alone cannot establish correct totals. Real PostgreSQL constraints need the separate [integration check](../../scripts/check_postgres.sh). Only the local commands have been verified.
