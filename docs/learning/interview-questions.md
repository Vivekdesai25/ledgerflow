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
The configured job compiles Python files and runs the local unit suite, including exports in both modes. A syntax pass alone cannot establish correct totals. The workflow also runs the [PostgreSQL integration check](../../scripts/check_postgres.sh) on a standard hosted runner.

## M03 · Ingestion trade-offs
**Why not use the newest captured_at value?**
Equal timestamps and corrections to historical captures can be missed. Ordered change IDs track writes independently of business time. Locking before allocation also prevents a later ID from committing ahead of an earlier uncommitted ID.

**Why keep both a checksum and an event key?**
The checksum catches renamed copies cheaply. A reordered file has different bytes, so I still check event identity and normalized financial facts within the same producer scope.

**How do you handle a conflicting duplicate?**
I retain the original accepted fact and quarantine the conflicting row with a reason and evidence reference. A payment update is legitimate when it arrives through the versioned database change log.

**What happens after a crash at commit time?**
I inspect the durable run. Success and the watermark commit together. If the work rolled back, a retry can process the saved bytes. A committed replay skips. This provides idempotent effects under repeated delivery, without guaranteeing exactly-once transport.

**Why advance past rejected rows?**
A row-level reject is accounted for and recoverable from the original batch. Blocking all good rows would delay unrelated payments. An unreadable document fails the whole attempt because its record boundaries cannot be trusted.

**What limits concurrency?**
A session lock permits one ingestion worker. This simplifies abandoned-run recovery. Higher throughput would require partitioned ownership and carefully coordinated checkpoint updates.

## M04 · Lakehouse design
**Why retain original bytes if Bronze contains JSON text?**
PostgreSQL JSONB can change whitespace and key order. A checksum verifies the original batch bytes. Row numbers associate parsed records with that delivery.

**Why use Parquet in Bronze?**
It stores typed columns and supports column pruning. A file alone has no table-wide update history. Immutable groups fit the evidence grain.

**What does lazy evaluation change?**
A DataFrame expression builds a plan. An action executes it. Timing plan construction alone misses the scan, shuffle and write.

**What does the window protect against?**
Several changes can target one payment in a single group. Reject contradictory equal versions first, then rank valid rows by source version and stable record ID.

**Where is ACID guaranteed?**
Each Delta transaction publishes one consistent table snapshot with atomic changes, isolation and durability subject to its storage. A separate manifest coordinates recovery across the three tables.

**How does a late capture survive?**
The export checks unprocessed run identities. Its event time can be older than the last observed date. Only its scoped source version determines replacement.

**How would you evolve a financial schema?**
Add a reviewed optional column in an isolated test. Reject incompatible amount types and unsupported contract versions. Do not turn on global automatic schema merging.

**Can time travel replace backups?**
No. Older snapshots still depend on retained files and transaction history. Independent recovery needs a separate retained copy.

**Why verify both the original evidence and the parsed input before applying financial rules?**
The first checksum detects changes to the delivery. The second checks the bytes Spark will read, including fields added by the exporter. A valid positive amount can still differ by one paise from the exported value. Conversely, unchanged bytes can contain an invalid status or refund. Business validation still has to check those rules.

## M05 · Defending the reconciliation
1. **Why exclude authorizations?** They can expire before collection. Only captured attempts enter gross.
2. **Why round per payment?** That is the fee contract. Rounding a grouped total can change a paise.
3. **Why split division and remainder?** The SQL keeps the multiplication within integer limits before adding the half-up offset.
4. **Which rule wins at an exact boundary?** The latest inclusive start for that merchant and gateway. A tie requires review.
5. **Why check a stored rule ID?** A valid foreign key can point to the wrong historical rate.
6. **How do you prevent refund fan-out?** Sum successful refunds per payment before joining the batch. Join cash once per reference.
7. **Why leave a missing difference null?** Outstanding cash may still arrive. There is no observed credit to compare yet.
8. **Can a late deposit match?** Yes. S7 matched financially and retained its late flag.
9. **How would you explain ₹977 due and ₹970 received with ₹7 extra fee?** ₹7 short minus ₹7 fee effect leaves zero unexplained.
10. **Why preserve ambiguous deposits?** Amount coincidence cannot prove identity. Include cash in the bank control and withhold allocation.
11. **What protects replay?** A deterministic run key, one transaction and a current pointer per scope. Historical totals must never be summed as current cash.
12. **How do you prove completeness?** Compare selected Silver facts to source projections and independently verify [financial controls](../reconciliation.md). Unknown fees block a complete expected total.
13. **Why can a later run be stale?** Its cutoff may advance while a payment revision regresses. Compare each ID against current evidence. A maximum across IDs hides partial regression.
14. **Can late cash resolve an exception without a payment change?** Yes. The bank can add a new reference while preserving all earlier evidence and payment versions.
15. **Why distinguish ZERO_NET from MATCHED?** No deposit was required or observed. A match would inflate the count of reconciled deposits, while overdue would create a false collection task.
