-- Latest attempt per stream and elapsed time, including unfinished work.
WITH history AS (
    SELECT b.source, b.scope, r.*,
           row_number() OVER (PARTITION BY b.source,b.scope ORDER BY run_id DESC) AS ordinal
    FROM ingestion.runs r JOIN ingestion.batches b USING (batch_id)
)
SELECT source, scope, run_id, status, coalesce(finished_at, now()) - started_at AS duration
FROM history WHERE ordinal = 1;

-- Recovery queue. RUNNING can also mean a currently active worker.
SELECT run_id, batch_id, attempt, started_at, status, error_code
FROM ingestion.runs WHERE status IN ('FAILED','INTERRUPTED','RUNNING') ORDER BY run_id;

-- Replays suppressed as whole files versus duplicate records in processed deliveries.
SELECT source, sum(records_read) AS inputs, sum(accepted) AS accepted, sum(rejected) AS rejected,
       sum(duplicates) FILTER (WHERE status='SUCCEEDED') AS duplicate_events,
       sum(duplicates) FILTER (WHERE status='SKIPPED') AS repeated_rows,
       sum(rolled_back) AS rolled_back
FROM ingestion.runs JOIN ingestion.batches USING (batch_id) GROUP BY source;

SELECT source, reason, count(*) FROM ingestion.records
WHERE outcome='rejected' GROUP BY source,reason;
SELECT * FROM ingestion.watermarks ORDER BY source,scope;

SELECT source,scope,filename,checksum,batch_id,run_id,attempt,status,previous_mark,new_mark
FROM ingestion.runs JOIN ingestion.batches USING (batch_id) ORDER BY run_id;

-- Counts must tie to the classified records for every committed load. Expect zero rows.
SELECT r.run_id FROM ingestion.runs r LEFT JOIN ingestion.records d USING(run_id)
WHERE status='SUCCEEDED' GROUP BY r.run_id
HAVING count(d.row_no) <> r.records_read
    OR count(*) FILTER (WHERE outcome='accepted') <> r.accepted
    OR count(*) FILTER (WHERE outcome='rejected') <> r.rejected
    OR count(*) FILTER (WHERE outcome='duplicate') <> r.duplicates;
