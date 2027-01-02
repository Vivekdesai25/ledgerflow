# M04 · From ingestion evidence to current facts

**Local verification · 2027-01-02** · The full PostgreSQL → Parquet → Delta demonstration passed. Measurements below are one local WSL run with small synthetic data.

## Setup and entry points
Work from the repository root on x86-64 Ubuntu with Python 3.12. The demo needs the cached postgres:16-alpine image and Docker Desktop integration. Review downloads before running the setup script.

```bash
./scripts/setup_spark.sh
./scripts/check_lakehouse.sh
```

[Setup](../scripts/setup_spark.sh) uses Python venv and [pinned pip packages](../requirements-spark.txt). It accepts an installed Linux Java 17 or extracts Temurin JRE 17.0.21.1+2 under .runtime. PySpark 4.0.2 supplies Spark, Scala 2.13.16 and Py4J 0.10.9.9. [Spark's support matrix](https://spark.apache.org/docs/4.0.2/) includes Java 17 and Python 3.12. [Delta's releases](https://docs.delta.io/releases/) pair Delta 4.0.1 with Spark 4.0.x. Delta's Scala 2.13 artifact matches Spark's binary line. Cache delta-spark_2.13 and delta-storage 4.0.1 from Maven Central and pass their local paths to spark.jars. No second Spark distribution, Ivy resolution on startup or JDBC driver is required.

The [harness](../scripts/check_lakehouse.sh) creates a fresh ignored data/m04.* directory, prints its path, runs M03 and exports two waves before PostgreSQL cleanup. The Spark test then uses only those local files. Keep the directory to inspect results. Run again for a separate demonstration. There is no destructive rebuild command.

For a live dedicated M03 lab, export from the nested shell using a stable name unique to this database generation. Repeat the export with the same name for later deliveries. Choose a different name after recreating the database. Identity collisions across independent producers also require distinct M03 scopes.

```bash
python3 -B -m processing.runner export --origin lab-a --root data/lakehouse
.venv-spark/bin/python -m processing.runner process --root data/lakehouse
```

The second command also works after lab shutdown with the same root. It processes unfinished and newly landed inputs. Do not mix environments or change a root's configuration during recovery.

## Data contract
- [Export](../processing/export.py) bulk-reads SUCCEEDED runs with detail rows. Interrupted, failed, empty and suppressed replays have no committed classified rows. M03 retains their attempt history. The export includes rejected and duplicate detail. A receipt follows successful landing of the exact batch bytes and structured input. A missing run ID remains eligible even if higher IDs have arrived.
- Evidence files are content-addressed by SHA-256. For gateway and bank they preserve original delivery bytes. For payments they preserve M03's serialized change extract, not PostgreSQL physical storage. Parsed payload text is a separate representation. For invalid rows it may be null. The batch checksum plus logical row number locates the evidence.
- Bronze stores one row per origin, run and logical row number. Independent database generations need distinct origins. Committed later attempts have distinct run identities. Bronze keeps source, scope, source version, business and event IDs, attempt, mode, checksum, evidence path, outcome, reason and timestamps. Original event text is retained in the payload or evidence.
- Quality decisions are immutable Parquet per input group. Rejections also land in quarantine with stage, reason, transformation time and the Bronze record ID. M03 reasons take precedence. Equal business versions with different normalized facts are rejected. A trusted existing version wins over a conflicting incoming value. Without an existing fact, quarantine all contradictory candidates for that version.
- [Validation](../processing/quality.py) uses an explicit envelope and source payload schema. It requires nonempty keys, matching business ID, positive signed 64-bit integer paise, valid offset-bearing event timestamps and known status and schema. It maps captures, credits and payment images into distinct kinds. Unknown optional payload attributes stay in Bronze. Missing required fields and incompatible money types go to quarantine. Approve new versions through contract review, migrations and new test fixtures before replaying against a separate managed root. No global schema auto-merge.

## Silver tables
Each path under silver/ is a separate Delta table keyed by source, scope and business ID. Keep totals separate. The current payment table retains only the latest valid change. Full input history stays in Bronze.

| Table | Business ID | Version and rule |
|---|---|---|
| gateway_captures | payment_id | Immutable version 0, one per scoped capture |
| bank_transactions | settlement_id | Immutable version 0, one scoped deposit |
| payments_current | payment_id | Positive change_id, update only on strict increase |

The M03 scope identifies the namespace for merchant and gateway IDs. Payment IDs are globally unique within the dedicated source database. The gateway and bank files do not independently supply a merchant ID. They must be scoped upstream where IDs can overlap. Never join on bare P1 alone.

## Parsed input integrity and legacy roots
The original SHA-256 protects the delivered batch bytes. A second SHA-256 covers the exact serialized bytes of each parsed run, including payloads, metadata, whitespace and row order. The input key identifies an origin and run. It cannot establish that the contents stayed the same.

[Export](../processing/export.py) serializes once, publishes a write-once `integrity/<input_id>.sha256` file and only then atomically links `inputs/<input_id>.json`. A digest alone cannot be discovered as input. A retry after the JSON link but before the export receipt checks the existing bytes and completes the receipt. The loader checks integrity before freezing new inputs and again on processing and recovery, even when Bronze exists. An integrity error blocks the group. Row quarantine is for data that passed file verification but failed a business or schema check.

**Upgrading from pre-M04-F01 artifacts** · Keep the old root unchanged for investigation. Missing digests block re-export of receipted inputs and processing of pending inputs. Completed groups are not retroactively certified. Never generate a digest from an untrusted local JSON file. For the demonstration, run `./scripts/check_lakehouse.sh` to build a fresh isolated root. With an authoritative M03 database, repeat the export and process commands above with a new empty root and the same origin. If neither the source nor a trusted backup containing both files exists, leave the input blocked. For damaged current artifacts, restore the exact trusted files before retrying.

This protects against accidental changes under the single-writer assumption. Anyone able to replace both data and digest could bypass the check. It does not authenticate the producer or validate the financial meaning of a delivered value.

## Recovery protocol
1. [One local writer](../processing/state.py) holds an advisory file lock. The immutable list of input hashes freezes the pending group. The next invocation resumes it before considering later inputs.
2. Verify pending row references and recheck the original evidence checksum on every attempt. A mismatch leaves the group pending until the exact bytes are restored. Publish one Snappy Parquet part per tiny group by same-filesystem directory rename. Persist the decision plan before writing Silver, so retry accounting stays consistent after a partial commit.
3. Publish rejects once. For each affected table, [MERGE](../processing/runner.py) only ranked inserts and newer payment revisions. Mark each table after its Delta commit. A crash in between repeats the guarded MERGE. Success in one table does not imply success in another.
4. Publish complete.json only after all outputs. It accounts for inserted, updated, unchanged, superseded, duplicate and rejected rows. These are logical decisions for the group. Count accepted M03 rows from the outcome column separately. A recovery retry can physically change fewer rows than the original plan. No M03 cursors are updated.

These guarantees assume a local filesystem, retained files and a single cooperating writer. No atomic multi-table snapshot, automatic repair of missing outputs, exactly-once transport, production-scale export, deletion capture or retention policy is provided. Use the completion manifest when consuming a group. Delta history requires both transaction logs and referenced data files. Time travel is not an independent backup.

## Verification scenario
The [fixture](../processing/scenario.py) exported seven committed runs, followed by two more. Both repeat exports returned zero. The [Spark suite](../tests/lakehouse_integration.py) verified the following results, including scope separation.

| Input | Rows | Verified effect |
|---|---:|---|
| Gateway demo | 9 | 6 captures worth 340,000 paise, one duplicate and two rejects |
| Bank | 6 | 6 credits worth 407,510 paise |
| Source payments | 8 | 8 images worth 450,000 paise |
| Historical gateway scope | 1 | Separate capture worth 100,000 paise |
| Payment correction and late insert | 2 | P1 gains 100 paise, P10 adds 1,500. Current total 451,600 paise. |

## Decisions and experiment
- **Spark** · Native expressions and windows support typed processing without Python UDF serialization. The [session](../processing/spark_session.py) limits CPU and shuffle tasks. This small example would be cheaper in plain SQL. Spark is here to exercise distributed execution semantics.
- **Parquet** · Column projection and typed storage suit repeat analysis. Coalescing tiny groups controls file count. Date partitioning would multiply small files. The test prints the physical projection plan, time to launch Spark, a warm filtered count, file count and compressed bytes. The count can prune more columns than the displayed projection. This is a diagnostic, with no throughput claim.
- **Delta** · A transaction log selects the consistent file set for each table version. This follows the file-and-log design in [Armbrust et al., VLDB 2020](https://www.vldb.org/pvldb/vol13/p3411-armbrust.pdf). The distinction between accessible columnar files and table-level management reflects [Lakehouse, CIDR 2021](https://www.cidrdb.org/cidr2021/papers/cidr2021_paper17.pdf). This experiment uses local storage and does not test cloud scale.

Regression checks: 33 lightweight tests and 11 ingestion integration tests passed. On the export-only path, all 26 distinct row IDs resolved to evidence matching its checksum. Gateway demo captures summed to 340,000 paise using only accepted rows in that scope. Silver matched this independent target.

## Measured outcomes
The Python environment and runtime occupied 657,240,064 allocated bytes combined (about 627 MiB). The retained demo root occupied 648 KiB. The installer checked the Temurin archive and pinned Python distributions with SHA-256 and the Delta jars against Maven Central SHA-1 digests. The environment used Python 3.12.3, Temurin 17.0.21.1+2, Spark 4.0.2, Scala 2.13.16 and Delta 4.0.1. Spark confirmed local[2], a 1 GiB configured driver heap, parallelism 2, four shuffle partitions, UTC and no UI. These are settings, not peak memory measurements.

| Stage | Rows in | Result | Delta history |
|---|---:|---|---|
| Bronze snapshot | 23 | 20 inserts, one duplicate, two M03 rejects | Parquet |
| Bronze increment | 3 | Two inserts and one update | Parquet |
| Silver gateway | 10 | Seven current across two scopes | v1 six inserts, v2 retry with zero writes, v3 historical insert |
| Silver bank | 6 | Six current | v1 six inserts |
| Silver payments | 10 | Nine current | v1 eight inserts, v2 one update and one insert, v3 stale MERGE with zero writes |

Each table began at v0 with CREATE TABLE. Payment time travel read v1 at 450,000 paise and current v2 at 451,600 before the deliberate stale write test. Replaying the original eight rows classified seven unchanged and one superseded. Directly challenging the MERGE predicate left the v2 balance intact at v3. The normal replay with a complete manifest created no transaction. Quarantine retained the amount and conflict reasons exactly once. A total of 23 accepted revisions became 22 current facts. Do not add the balances of these overlapping streams.

The integration suite interrupted processing after Bronze publication, after a gateway commit before its marker, and before group completion. Each attempt recovered the frozen inputs. Twenty adversarial and valid schema cases included a 9,007,199,254,740,993-paise integer. An isolated ALTER TABLE added a nullable column without changing old rows.

Spark startup took 6.574 seconds. Initial Bronze used one 13,166-byte Snappy file. The plan read source, run_id and row_no and pushed the gateway predicate into the Parquet scan. The warm filtered count found nine rows in 0.222 seconds. Both Bronze files totaled 22,869 bytes. These timings include local scheduling effects, and are unsuitable for estimating production throughput.
