CREATE SCHEMA IF NOT EXISTS ops;
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS mart;
CREATE TABLE IF NOT EXISTS ops.environment (singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), mode text NOT NULL CHECK(mode IN ('demo','internal')));
CREATE TABLE IF NOT EXISTS ops.sites (site text PRIMARY KEY, client text NOT NULL, description text NOT NULL, aliases jsonb NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS ops.batches (
 id uuid PRIMARY KEY, period text NOT NULL CHECK(period ~ '^20[0-9]{2}-(0[1-9]|1[0-2])$'), site text NOT NULL REFERENCES ops.sites,
 status text NOT NULL CHECK(status IN ('draft','approved','running','failed','published','noop','cancelled')),
 stage text NOT NULL DEFAULT 'preview', base_snapshot uuid, reviewer text, review_note text, aliases jsonb NOT NULL DEFAULT '{}',
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(), approved_at timestamptz, error text
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_partition ON ops.batches(period,site) WHERE status IN ('approved','running');
CREATE TABLE IF NOT EXISTS ops.ingestion_files (
 id uuid PRIMARY KEY, batch_id uuid NOT NULL REFERENCES ops.batches, sha256 text NOT NULL, filename text NOT NULL,
 archive_path text NOT NULL, state text NOT NULL, payload jsonb, error text,
 UNIQUE(batch_id,sha256)
);
CREATE TABLE IF NOT EXISTS ops.pipeline_runs (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, batch_id uuid NOT NULL REFERENCES ops.batches,
 stage text NOT NULL, state text NOT NULL, recorded_at timestamptz NOT NULL DEFAULT now(), detail text
);
CREATE TABLE IF NOT EXISTS ops.validation_errors (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, batch_id uuid NOT NULL REFERENCES ops.batches,
 severity text NOT NULL, code text NOT NULL, detail text NOT NULL
);
CREATE TABLE IF NOT EXISTS ops.snapshots (
 id uuid PRIMARY KEY REFERENCES ops.batches, period text NOT NULL, site text NOT NULL REFERENCES ops.sites,
 created_at timestamptz NOT NULL DEFAULT now(), published_at timestamptz,
 money_tolerance numeric(18,6) NOT NULL, days_tolerance numeric(18,6) NOT NULL
);
CREATE TABLE IF NOT EXISTS raw.records (
 id uuid PRIMARY KEY, file_id uuid NOT NULL REFERENCES ops.ingestion_files, kind text NOT NULL,
 record_key text NOT NULL, employee_code text, name text, designation text, data jsonb NOT NULL,
 page integer NOT NULL, source_row integer NOT NULL, match_method text NOT NULL
);
CREATE TABLE IF NOT EXISTS ops.snapshot_records (
 snapshot_id uuid NOT NULL REFERENCES ops.snapshots, record_id uuid NOT NULL REFERENCES raw.records,
 PRIMARY KEY(snapshot_id,record_id)
);
CREATE TABLE IF NOT EXISTS ops.snapshot_registers (
 snapshot_id uuid NOT NULL REFERENCES ops.snapshots, kind text NOT NULL, state text NOT NULL, file_id uuid NOT NULL REFERENCES ops.ingestion_files,
 PRIMARY KEY(snapshot_id,kind)
);
CREATE TABLE IF NOT EXISTS ops.current_snapshots (
 period text NOT NULL, site text NOT NULL REFERENCES ops.sites, snapshot_id uuid NOT NULL REFERENCES ops.snapshots,
 PRIMARY KEY(period,site)
);
CREATE TABLE IF NOT EXISTS ops.reconciliation_exceptions (
 snapshot_id uuid NOT NULL REFERENCES ops.snapshots, exception_key text NOT NULL, check_name text NOT NULL,
 employee_code text, designation text, difference numeric(18,6), detail text NOT NULL,
 review_status text NOT NULL DEFAULT 'open', review_note text, reviewed_by text, reviewed_at timestamptz,
 PRIMARY KEY(snapshot_id,exception_key)
);
CREATE INDEX IF NOT EXISTS records_kind_key ON raw.records(kind,record_key);
CREATE INDEX IF NOT EXISTS records_employee ON raw.records(employee_code);
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_constraint WHERE conname='batches_base_snapshot_fk' AND conrelid='ops.batches'::regclass) THEN
  ALTER TABLE ops.batches ADD CONSTRAINT batches_base_snapshot_fk FOREIGN KEY(base_snapshot) REFERENCES ops.snapshots(id);
 END IF;
END $$;
