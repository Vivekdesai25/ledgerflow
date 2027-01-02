# Debugging notebook
These observations come from local M02 fixture investigations. They are reproducible examples, with no production incident implied.

## Why did S7 disappear?
I queried the same snapshot with three UTC cutoffs on 2027-01-02. The source held a B7 row throughout. [compare_credits](../../generators/checks.py) hides it until its posting time.

| Cutoff UTC | Visible paise | Status |
|---|---:|---|
| 06:07, exactly due | unknown | pending |
| 06:08 | unknown | missing |
| 07:00, posted | 58,620 | late |

The strict deadline comparison explains the first transition. The posting clears the shortfall while retaining evidence of lateness. Check the cutoff and timezone before changing any data. [Repeat the investigation](hands-on-exercises.md).

## Why did one repeated ID fail?
I appended a copy of E1 in memory with occurred_at changed to 08:00 UTC. The checker raised `ValueError: conflicting event`. E4's identical repeat was accepted and flagged. Comparing only IDs would conceal this difference. Regenerating the fixed snapshot restores the original in-memory inputs. The [conflicting delivery test](../../tests/test_source.py) reproduces the check.

## Local environment
The first Docker image listing hit a socket permission denial in a restricted shell. The authorized Docker check found no cached PostgreSQL image. After the approved pull, the [integration script](../../scripts/check_postgres.sh) passed on PostgreSQL 16.16. Check execution context and image availability separately. No socket permission change was needed.

## M03 · The lab exited without printing a run
During a scripted lab check the database setup passed, but the nested shell received no commands. Docker exec with interactive input had consumed the here-document during a psql -c call. I changed [the script](../../scripts/check_postgres.sh) to attach standard input only when SQL actually comes from a stream. Repeating the same check printed all six attempts and audit history. A successful setup exit alone had been insufficient evidence.

## M03 · Passing tests followed by exit code 1
An independent review observed a failure after the PostgreSQL tests passed. The old EXIT trap checked once immediately after `docker stop`. A container started with `--rm` can still appear in that first listing. Simulating a delayed removal reproduced exit 1 and showed that the trap could also replace an earlier test failure code of 42.

The [cleanup trap](../../scripts/check_postgres.sh) saves the incoming status and checks the exact container ID immediately, then up to 20 more times at 250 ms intervals. A stop error, listing error or timeout is reported and fails an otherwise successful run. An existing test failure keeps its original code.

Ten simulated cases covered immediate and delayed removal, timeout and both Docker command failures with incoming codes 0 and 42. Three consecutive runs with cached PostgreSQL each passed all 11 integration tests, exited 0 and left no test containers.

## M04 · Docker engine unavailable
The initial baseline found no WSL Docker socket and reported a missing Docker Desktop Linux engine pipe. Once the engine became available, the Linux client reported Docker 29.10.2 and the same baseline passed all 11 ingestion tests. Check Docker Desktop availability before changing the loader or installing another engine.

## M04 · More Delta versions than business changes
The gateway table reached v2 before the historical insert. Reading the operation metrics in its Delta log showed that v2 inserted and updated zero rows. The simulated interruption occurred after the first MERGE committed and before its marker. The retry safely ran MERGE again. A deliberate stale payment MERGE also recorded a zero-write transaction. Check the operation metrics, scoped IDs and balance before treating a new table version as new cash.

## M04-F01 · A one-paise edit passed the original checksum
I reproduced the review finding on a copy of gateway run 3 from the original M04 demo. Changing 30,000 to 30,001 paise in the parsed JSON left the raw batch and lineage intact. The old verified_paths accepted it. Both amounts are positive integers, so an amount-range check would also pass.

The [exporter](../../processing/export.py) now saves a separate digest of the exact bytes it publishes. [Verification](../../processing/state.py) checks those bytes before parsing and retains the original evidence check. The regression suite edits temporary copies before Bronze and after a simulated interruption. See [recovery guidance](../lakehouse.md#parsed-input-integrity-and-legacy-roots).

## M05 · Two failures observed in the lab
1. The support export raised JSONDecodeError on line two. PostgreSQL json_agg separated objects with newlines. The existing psql reader decodes one line at a time. Using jsonb_agg and jsonb_build_object returned one compact value. Both waves then exported.
2. The first Spark assertion assumed P10 had 1,465 paise net. Its December 1 capture predates R1’s December 31 start. The SQL correctly left the total unknown. The revised [integration test](../../tests/reconciliation_integration.py) checks both missing membership and missing rate. It also verifies the signed two-paise change in P1’s expected fee.

## M05 independent review · reproduced at cc91dd3
- **F01** · Publishing P1 revision 2 then a previously unseen revision 1 at the same cutoff changed the current version to 1. The pointer compared cutoffs alone. The [guard](../../reconciliation/engine.py) now keeps that second result historical. [Regression tests](../../tests/test_reconciliation.py) also challenge mixed revisions, missing records, late cash and independent scopes.
- **F02** · With 97,700 paise refunded against P1 and B1 removed, S1 returned zero expected, null actual, zero outstanding and OVERDUE. The missing-credit branch ran without testing the balance. The zero-net branch now precedes deadlines. Tests cover both sides of the deadline, grouped nets, unexpected deposits and review precedence.
