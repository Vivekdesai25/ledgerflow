# Why these technologies?
Start with the guarantee each tool provides. For example, a duplicate settlement allocation should fail even if a caller skips Python checks.

| Choice | Where it helps | Alternative and trade-off |
|---|---|---|
| Python 3.12 standard library | [Fixtures](../../generators/fixture.py) use seeded randomness, JSON and CSV. Tests run without package installs. | A dataframe library could simplify larger tabular transforms but adds a dependency for these tiny inputs. |
| PostgreSQL | [Keys and indexes](../../sql/migrations/001_source.sql) enforce relationships and one captured attempt per order. | CSV travels easily but relies on every reader to check references. SQLite would exercise a different SQL dialect and loading path. |
| Integer paise | [Fee function](../../generators/money.py) rounds once per capture. At 230 basis points, 500 paise yields 11.5 paise rounded to 12. | Fixed decimal also works with an explicit scale and rounding rule. Binary floats risk rounding drift. |
| Disposable Docker container | [Integration script](../../scripts/check_postgres.sh) gives each run empty databases and leaves the cached image. | A persistent database helps manual exploration but stale rows can affect repeat runs. |

**Interview takeaway** · A foreign key proves the payment exists. It cannot alone prove several successful refunds stay within its amount. The snapshot checker handles that aggregate. Concurrent refund enforcement remains future work.

## M04 · Processing trade-offs
[Decision notes](../lakehouse.md) compare Spark expressions with plain SQL, Parquet with logged Delta tables and single-writer recovery with a multi-table transaction. The selected architecture prioritizes revision safety and traceability. The tiny sample cannot establish a performance advantage.

## M05 · Why two SQL environments?
Spark reads versioned Delta facts with native projections. Python’s bundled SQLite handles the bounded [financial stages](../reconciliation.md) and one transaction for all result tables. It avoids a second running service and permits lightweight failure tests. Collecting rows on the driver limits scale. Larger data would favor distributed joins with explicit publication coordination across output tables.
