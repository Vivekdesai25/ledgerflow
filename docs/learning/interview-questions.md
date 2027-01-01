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
