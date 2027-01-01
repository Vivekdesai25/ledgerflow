# Trace P6 through the code
P6 is a ₹500 capture with a ₹125 refund. The gateway charges ₹11.50 on the original amount. The expected deposit is ₹363.50.

1. [generate](../../generators/fixture.py) returns table rows and raw deliveries. Defaults use seed 42 and 2027-01-01. The seed changes buyer assignment in fixed mode. [sample](../../generators/sample.py) instead uses [configured probabilities](../../config/sample.toml).
2. [inspect_snapshot](../../generators/checks.py) indexes IDs and checks relationships. Its refund_totals helper includes only successful returns. expected_cash validates the assigned historical rule for allocated payments and calls [fee](../../generators/money.py).
3. compare_credits checks bank visibility at the supplied cutoff. At 2027-01-03 UTC the S6 result is `[36350, 36350, 0, "on_time"]`. The fields are expected paise, actual paise, shortfall and timing. The cutoff assumes all other records are already available.
4. [Source tests](../../tests/test_source.py) compare results with [hand-written expectations](../../tests/fixtures/expected.json). The CLI exports data separately. It does not automatically call the snapshot checker.
5. For the SQL path, emit_seed writes COPY blocks. [verify_cash.py](../../tests/verify_cash.py) checks [batch query](../../sql/analysis/batch_cash.sql) output independently of the Python checker.

**Interview trade-off** · Indexing rows in memory makes IDs easy to follow. All rows must fit in memory. The configurable generator caps orders at 100, so this exercise establishes correctness on small cases only.
