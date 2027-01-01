# Follow the evidence
A checkout, a gateway message and a deposit answer different questions. For order O1, attempt A0 failed, A1 captured P1 and deposit B1 paid settlement S1. Each ID gives an investigator a place to look.

## Implemented in M02
```mermaid
flowchart LR
  F[Fixed or configured Python generator] --> T[Table rows]
  F --> E[Gateway deliveries]
  T --> C[Python snapshot checks]
  E --> C
  T --> X[Bank CSV and settlement JSON]
  T --> P[COPY into PostgreSQL]
  P --> B[SQL batch totals]
  C --> V[Default fixture tests]
  B --> V
  H[Hand-written expectations] --> V
```

The [ER diagram](../source.md) describes relationships inside PostgreSQL. Python checks see raw gateway events as well. The database test loads generated COPY statements directly. The JSON and CSV exports are separate outputs. There is no file ingestion service yet.

## Design trade-off
Two checks catch different defects. Python can see replayed E4. SQL can expose a join that repeats a bank credit. Both share generated inputs, so the independent [expected amounts](../../tests/fixtures/expected.json) matter. Only the fixed fixture has this complete comparison.

**Planned** · The [target diagram](../architecture.md) adds incremental ingestion, distributed processing, orchestration, reporting and publication.
