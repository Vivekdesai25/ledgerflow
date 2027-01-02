# M05 · What reached the bank?

Run `./scripts/check_reconciliation.sh` from the repository root with the [M04 environment](lakehouse.md). It runs the existing PostgreSQL → Spark lab once and leaves a fresh ignored directory printed as “Retained lakehouse”. Use the [inspection queries](learning/important-sql-queries.md#m05--inspect-one-run) to distinguish historical results from current balances.

## Verified operational example

At **2027-01-03 00:00 UTC**, payment Delta v1 and bank v1 give eight captures, seven batches and six deposits. ₹4,500 gross − ₹103.50 fees − ₹125 successful refunds = **₹4,271.50 due**. The bank received ₹4,075.10. Five batches matched, S3 was overdue ₹195.40 and S5 was short ₹1. No pending amount or unexplained difference remained. Three review flags identify two cases (S3 overdue, S5 amount and P5 fee). Flags are reasons, never additive losses.

| Checkpoint | What changed |
|---|---|
| Jan 2 at 06:07 UTC | S7 pending ₹586.20 at its deadline, S3 overdue ₹195.40 |
| 06:08 UTC | ₹781.60 overdue. Neither missing credit has a known difference |
| Jan 3 baseline | S7 credited at 07:00 UTC Jan 2, matched and late. S8 combines P8 and P9 into one ₹1,465.50 deposit |
| Same cutoff, payment v2 | Nine captures ₹4,516. P10 predates R1 and lacks membership. Full fees and net are unknown. Known fees ₹103.52, known net ₹4,272.48. Four matched, two mismatched, one overdue, seven review flags. Same cash, refund and outstanding totals |

P1 increased by ₹1. Its expected fee rose ₹0.02 while the charge stayed fixed. S1 is now ₹0.98 short, comprising −₹0.02 fee effect and ₹1 unexplained. Combined with S5, the ₹1.98 confirmed difference splits into ₹0.98 fee effect and ₹1 unexplained. A negative expected-minus-actual difference means overpayment. Attribution is an accounting decomposition, not proof of causality.

## Input contract

[Snapshot and Spark adapter](../reconciliation/inputs.py) · [Source keys](source.md) · [Export sequence](../processing/scenario.py)

Each wave reads a single PostgreSQL statement in the isolated lab. Its JSONB snapshot has a separate SHA-256 receipt. Spark selects these Delta versions by source, scope and origin `lab`. All selected values must agree with the payment and bank projections in that wave before processing. Those projections are completeness checks only. The lab explicitly maps these two feeds to scope `operational`.

| Input | Grain and use |
|---|---|
| Silver payments_current, source.payments | One latest revision per payment ID. Capture amount, time, attempt and referenced rule |
| Silver bank_transactions, demo | One credit per settlement reference, event ID identifies bank row. Bank CSV and operational seed share the same generator |
| payment_attempts → orders | Attempt ID supplies gateway and status. Order ID supplies merchant and full amount. Source FKs enforce identities |
| merchant_fee_rules | Rule ID, merchant, gateway, inclusive effective start and basis points |
| refunds | Refund ID → payment, amount, status and request time |
| settlements | Settlement ID, merchant, gateway, report and due instants. Source supplies the latest capture’s next-day deadline |
| settlement_items | One payment in a batch, with charged fee |

Gateway demo ₹3,400 and historical gateway rows belong to separate streams. Never add them to operational collections. The 26 Bronze rows and 22 current Silver facts include other streams and revisions. M04 quarantine and deduplication happen upstream. M05 flags duplicates visible at its own boundary only.

## Calculation and publication

1. [Payment SQL](../sql/reconciliation/01_payments.sql) joins captured attempts to orders. Rank applicable fee starts descending within each payment, retaining ties for review. Compare the selected rule to the recorded ID. Sum successful refunds before joining membership. Missing, tied or invalid rates leave expected fees null. A wrong reference with a unique valid rate still allows recalculation and requires review.
2. [Batch SQL](../sql/reconciliation/02_matching.sql) sums known member nets only for complete groups. Multiple memberships invalidate affected groups. A missing assignment stays in payment results. Group deposits separately, then left join by exact ID. No amount matching. Multiple distinct credits for one reference require review. A missing positive balance is pending through the deadline and overdue afterward. Review takes precedence over automatic matching.
3. [Exceptions](../sql/reconciliation/03_exceptions.sql) retains independent reasons including orphan cash, unsupported post-report refunds and debit batches. [Controls](../sql/reconciliation/04_controls.sql) distinguish all cash from allocated cash, known subtotals from complete totals and comparable differences from outstanding balances. [Python checks](../reconciliation/engine.py) independently verify uniqueness, source sums, historical fees, group arithmetic and allocation before commit.
4. A single SQLite transaction publishes five tables. **reconciliation_runs** holds one distinct scope, UTC cutoff, canonical input and SQL digest combination with processing time and input JSON (including Delta versions, snapshot digest and Silver record/run IDs). **payment_reconciliation** has one eligible payment per run, **settlement_reconciliation** one reported batch, **reconciliation_exceptions** one reason per affected entity and **reconciliation_control_totals** one row per run. Join on run_id. **current_runs** selects the latest published cutoff per scope. A correction at equal cutoff must pass the freshness check. Replaying a stored result or backfilling an older cutoff cannot move it back.

## Current and historical results

Business event time says when a capture or credit occurred. The reconciliation as-of cutoff selects events to include. A source revision orders corrections to one payment. Snapshot freshness compares the entire incoming scope against its current inputs. Publication time records when the run was written and cannot establish freshness.

[The publication guard](../reconciliation/engine.py) checks inside the same SQLite write transaction as the result inserts. At equal or later cutoff, require the same origin and no missing or decreasing previously supplied payment or bank Delta version. Compare each normalized payment ID individually, including records outside the cutoff. Each must remain present at an equal or higher revision. Equal revisions must agree on business fields. Missing payment versions default to the fixture baseline 0. Invalid revision types or negative values fail validation.

New payments and additional support rows such as late bank credits are allowed. Unversioned support must retain previous business rows, except order amounts checked against eligible captures. No deletion markers or ordering for in-place support edits exist. A changed or missing support row, conflicting payment, mixed revision directions or earlier cutoff keeps the run historical. Resolve by providing a complete compatible snapshot. Compare the returned run ID with current_runs for that scope before treating the totals as current. Replays never move the pointer. The guard cannot repair an already regressed pointer without a trusted fresh publication.

## Zero-net settlements

[Matching](../sql/reconciliation/02_matching.sql) checks review conditions before ZERO_NET and deadlines. A valid ₹1,000 capture less ₹23 fee and ₹977 successful refund leaves zero. No credit means no pending or overdue flag, zero outstanding and null actual and difference. A ₹1 credit instead produces AMOUNT_MISMATCH with −100 paise difference. [Controls](../sql/reconciliation/04_controls.sql) count zero_net separately from matched deposits. Python recomputes the count from member nets and bank evidence. Existing databases gain the column on the next new run. Earlier rows retain null because that count was never measured.

## Boundaries and recovery

Single writer, controlled snapshots, 1,000 rows per input and conservative signed integer limits. SQLite ships with this Python environment and provides rollback across these local tables. The transaction excludes upstream PostgreSQL, files and Delta. Never mix waves. Stop on altered snapshots, conflicting same-version identities, broken capture relationships or failed controls. Restore a trusted pair or run a fresh demo without deleting old roots. Retry publication after fixing the cause. Failed attempts leave no completed run. The demonstration tests [rollback and retry](../tests/test_reconciliation.py) and [Silver replay](../tests/reconciliation_integration.py).

Cutoff filters event times within the selected snapshot. Request time proxies success time for successful refunds because the source lacks a completion instant. This is a restatement, not a reconstruction of everything known at that instant. Settlement deadlines come from the seed. No post-settlement adjustment ledger, FX, split deposits, holiday calendar or distributed reconciliation. Never aggregate across historical runs.
