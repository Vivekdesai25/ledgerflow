# First investigation · where did ₹424.90 go?

## Beginner
An attempt is a try at paying. A capture actually collects money. A bank deposit can cover several captures. In the [fixture](../../generators/fixture.py), A0 fails before A1 succeeds. E4 arrives twice but records one capture. P8 and P9 together produce just one ₹1,465.50 credit.

| Default snapshot at 2027-01-03 UTC | INR |
|---|---:|
| Captured | 4,500.00 |
| Less expected fees at 2.30% | 103.50 |
| Less successful partial refund | 125.00 |
| Expected | 4,271.50 |
| Less missing S3 and excess S5 fee | 196.40 |
| Received | 4,075.10 |

S7 arrived late but is already in received cash. Counting it again would inflate the gap.

## Developer
From the repository root run the [quick start](../../README.md). Python's standard library makes this first pass reproducible without a database. The seed controls customer assignment. Amounts and exceptions stay fixed for hand verification. The [checker](../../generators/checks.py) indexes IDs, sums successful refunds, selects the applicable rate, groups captures and checks bank timing. The cutoff controls credit visibility only. It assumes captures, refunds and batch reports are already known.

[Expected rows](../../tests/fixtures/expected.json) are hand-written arrays of expected paise, actual paise, shortfall and timing. Null means no observed credit. Only [tests](../../tests/test_source.py) load them. A malformed [raw event](../../tests/fixtures/invalid_event.json) tests rejection without inserting invalid source records.

Read [batch_cash.sql](../../sql/analysis/batch_cash.sql) from top to bottom. The first CTE (named query) sums refunds per payment. The second sums payments per settlement. A left join retains S3 with no deposit. SQL uses the assigned fee rule, so validate that assignment first. SQL is a draft until run in PostgreSQL.

## Exercise and interview
- Run `python3 -B -m unittest discover -s tests -k deadline`. Change the test cutoff just before and after the S7 posting. Predict which status changes. Restore your edit and rerun the suite.
- Why is a unique event ID unsafe on raw input? It would discard replay evidence. Deduplicate downstream and investigate conflicting payloads.
- Why avoid summing bank amounts after joining to items? One row per capture repeats a shared credit. Aggregate to batch grain first.
- If a refund fails validation, inspect the payment ID and total successful returns before retrying. If COPY reports duplicate keys, check whether the database already contains this seed. Use a fresh isolated database and preserve existing data.
- At scale, replace in-memory indexes with partitioned joins and test concurrency, negative batches and late corrections explicitly.
