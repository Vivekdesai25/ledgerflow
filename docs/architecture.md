# Target architecture

M03 adds [incremental intake](ingestion.md) to the Python fixtures and PostgreSQL source. The full diagram below is the target. Only gateway JSON, bank CSV and PostgreSQL payment changes currently feed the ingestion schema.

```mermaid
flowchart TD
  A[PostgreSQL orders, captures, refunds and rates] --> I[Configured ingestion]
  B[Gateway JSON, settlement reports and bank CSV] --> I
  O[Airflow schedules and retries] --> I
  I --> R[Bronze immutable originals and Parquet]
  R --> S[PySpark validation and deduplication]
  S --> D[Silver Delta tables]
  S --> Q[Rejected records with reasons]
  D --> F[Financial reconciliation and exceptions]
  F --> P[Validated Parquet boundary]
  P --> G[dbt Core and DuckDB gold facts and dimensions]
  G --> E[Small checked public snapshots]
  E --> W[Static React and TypeScript explorer]
  I --> T[Run IDs, source versions, counts and watermarks]
  F --> T
  G --> T
```

## ADR 001 · Operational source
CSV alone is easy to replay but cannot enforce relationships between an attempt, capture and refund. Choose PostgreSQL for transactional constraints and SQL practice. It adds a local runtime and cross-row totals still need checks. Keep malformed and repeated deliveries outside constrained tables. Retain the raw timestamp text in source artifacts before converting to UTC.

## Boundaries
Advance a source watermark only after successful validation and durable writes. Keep source identifiers and run IDs through retries and backfills. Isolate orchestration from Spark memory use. Delta supplies versioned state, while a narrow Parquet export avoids coupling DuckDB to a particular Delta reader. Use dbt tests before publishing aggregates. A failed export leaves the last good snapshot available.

The browser gets only synthetic, bounded artifacts with freshness and coverage. Trace a transaction, explain money flows and label simulated failures. Use Vite, Tailwind and ECharts with configurable base paths. No database credentials or live administrative endpoints. Verify hosting terms and get permission before release.

## ADR 002 · M03 implemented path
```mermaid
flowchart LR
    F[Gateway JSON and bank CSV] --> B[Scoped bytes and checksum]
    P[Source payments] --> C[Serialized change log]
    C --> B
    B --> R[Register attempt]
    R --> T{Validate and classify}
    T --> D[Accepted, duplicate or quarantined row]
    D --> W[Commit detail, cursor and success together]
    T --> X[Rollback work and retain failed attempt]
    X --> R
    W --> V[Latest accepted versions]
```

Business timestamps miss later updates. A small trigger log provides ordered payment versions at the cost of serializing writers. Files use an identity ledger because arrivals can be out of order. Original bytes stay in PostgreSQL with run lineage. The current view and raw evidence provide a future export boundary. M04 adds a Parquet writer after this boundary.

## M04 · Local processing design
```mermaid
flowchart TD
    A[M03 successful run details and batch bytes] --> B[Bulk read through local psql]
    B --> E[Evidence by checksum]
    B --> I[Immutable input per origin and run]
    I --> G[Freeze pending inputs]
    G --> P[Snappy Bronze Parquet]
    P --> Q[Spark validation and revision windows]
    Q --> D[Durable decision plan]
    D --> X[Quarantine Parquet]
    D --> S[Three guarded Silver Delta merges]
    X --> M[Local group completion marker]
    S --> M
```
The [lakehouse guide](lakehouse.md) describes the boundaries. M03 remains the owner of source watermarks. The exporter reads each missing run from committed history, including a lower run ID committed later.

## M05 · Scoped financial results
A single PostgreSQL support snapshot per wave accompanies the export. Spark projects pinned payment and bank Delta versions and checks them against that snapshot. [Reconciliation SQL](reconciliation.md) publishes a bounded local SQLite history with a current pointer per scope. The temporal joins and financial calculations run after Spark projection.
