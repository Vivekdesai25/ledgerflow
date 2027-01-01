# Target architecture

The first slice uses Python fixtures and a PostgreSQL source contract. The rest is a design for later milestones.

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
