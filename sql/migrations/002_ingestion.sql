BEGIN;
CREATE SCHEMA ingestion;

-- Serialize writers before allocating IDs so a later commit cannot hide an older ID.
LOCK TABLE source.payments IN SHARE ROW EXCLUSIVE MODE;
CREATE TABLE ingestion.payment_changes (
    change_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    payload jsonb NOT NULL
);
INSERT INTO ingestion.payment_changes (payload)
SELECT to_jsonb(p) FROM source.payments p ORDER BY payment_id;

CREATE FUNCTION ingestion.log_payment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.payment_id <> NEW.payment_id THEN
        RAISE EXCEPTION 'payment identity is immutable';
    END IF;
    PERFORM pg_advisory_xact_lock(31002);
    INSERT INTO ingestion.payment_changes (payload) VALUES (to_jsonb(NEW));
    RETURN NEW;
END $$;
CREATE TRIGGER payment_version AFTER INSERT OR UPDATE ON source.payments
FOR EACH ROW EXECUTE FUNCTION ingestion.log_payment();

CREATE TABLE ingestion.batches (
    batch_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source text NOT NULL,
    scope text NOT NULL,
    schema_version integer NOT NULL CHECK (schema_version > 0),
    checksum text NOT NULL CHECK (length(checksum) = 64),
    evidence bytea NOT NULL,
    received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (source, scope, schema_version, checksum)
);

CREATE TABLE ingestion.runs (
    run_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id bigint NOT NULL REFERENCES ingestion.batches,
    filename text NOT NULL,
    attempt integer NOT NULL CHECK (attempt > 0),
    mode text NOT NULL CHECK (mode IN ('full','incremental','backfill','replay')),
    started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at timestamptz,
    status text NOT NULL DEFAULT 'RUNNING'
        CHECK (status IN ('RUNNING','SUCCEEDED','SKIPPED','FAILED','INTERRUPTED')),
    records_read integer NOT NULL DEFAULT 0,
    accepted integer NOT NULL DEFAULT 0,
    rejected integer NOT NULL DEFAULT 0,
    duplicates integer NOT NULL DEFAULT 0,
    rolled_back integer NOT NULL DEFAULT 0,
    previous_mark bigint NOT NULL,
    new_mark bigint NOT NULL,
    error_code text,
    UNIQUE (batch_id, attempt),
    CHECK (new_mark >= previous_mark AND previous_mark >= 0),
    CHECK (least(accepted,rejected,duplicates,rolled_back) >= 0),
    CHECK (records_read = accepted + rejected + duplicates + rolled_back),
    CHECK ((status = 'RUNNING') = (finished_at IS NULL)),
    CHECK (status = 'SUCCEEDED' OR previous_mark = new_mark)
);

CREATE TABLE ingestion.watermarks (
    source text NOT NULL,
    scope text NOT NULL,
    position bigint NOT NULL CHECK (position >= 0),
    run_id bigint NOT NULL REFERENCES ingestion.runs,
    PRIMARY KEY (source, scope)
);

-- Every classified input points back to its exact bytes via run -> batch.
CREATE TABLE ingestion.records (
    run_id bigint NOT NULL REFERENCES ingestion.runs,
    row_no integer NOT NULL CHECK (row_no > 0),
    source text NOT NULL,
    scope text NOT NULL,
    event_id text,
    business_id text,
    version bigint NOT NULL DEFAULT 0,
    outcome text NOT NULL CHECK (outcome IN ('accepted','duplicate','rejected')),
    reason text,
    payload jsonb,
    processed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (run_id, row_no),
    CHECK ((outcome = 'rejected') = (reason IS NOT NULL)),
    CHECK (outcome = 'rejected' OR
        (payload IS NOT NULL AND event_id IS NOT NULL AND business_id IS NOT NULL))
);
CREATE UNIQUE INDEX one_business_version
    ON ingestion.records (source, scope, business_id, version) WHERE outcome = 'accepted';
CREATE UNIQUE INDEX one_event
    ON ingestion.records (source, scope, event_id) WHERE outcome = 'accepted';
CREATE INDEX event_lookup ON ingestion.records (source, scope, event_id)
    WHERE outcome <> 'rejected';

CREATE VIEW ingestion.current_records AS
SELECT DISTINCT ON (source, scope, business_id) *
FROM ingestion.records WHERE outcome = 'accepted'
ORDER BY source, scope, business_id, version DESC;
COMMIT;
