-- =====================================================================
-- 0002: legacy spreadsheet import
-- Raw rows land in a staging schema first, are normalised and validated
-- there, and only clean rows are loaded into the domain tables.
-- =====================================================================
SET search_path = tdm;

-- Where a run came from: entered in the app or imported from a legacy sheet.
ALTER TABLE run ADD COLUMN source text NOT NULL DEFAULT 'app'
    CHECK (source IN ('app', 'import'));

-- Name variants found in old sheets ("Sara", "S. Conti", "conti") -> canonical entity.
CREATE TABLE alias (
    kind      text NOT NULL CHECK (kind IN ('driver', 'layout', 'compound', 'vehicle')),
    alias     text NOT NULL,                 -- stored lower-case, trimmed
    entity_id integer NOT NULL,
    PRIMARY KEY (kind, alias),
    CHECK (alias = lower(btrim(alias)))
);

CREATE SCHEMA staging;

CREATE TABLE staging.import_batch (
    batch_id    integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    file_name   text NOT NULL,
    file_sha256 char(64) NOT NULL UNIQUE,    -- the same file is never imported twice
    imported_at timestamptz NOT NULL DEFAULT now(),
    rows_total  integer NOT NULL DEFAULT 0,
    rows_loaded integer NOT NULL DEFAULT 0,
    rows_rejected integer NOT NULL DEFAULT 0
);

CREATE TABLE staging.import_row (
    batch_id    integer REFERENCES staging.import_batch ON DELETE CASCADE,
    row_number  integer,
    raw         jsonb NOT NULL,              -- the row exactly as found in the sheet
    status      text NOT NULL CHECK (status IN ('loaded', 'rejected', 'duplicate')),
    errors      text[] NOT NULL DEFAULT '{}',
    fingerprint text,                        -- normalised content, detects re-imports
    run_id      integer REFERENCES tdm.run ON DELETE SET NULL,
    PRIMARY KEY (batch_id, row_number)
);

-- The same run can be loaded only once, even from two different files.
CREATE UNIQUE INDEX import_row_loaded_once
    ON staging.import_row (fingerprint) WHERE status = 'loaded';

-- Imported runs have no plan: report them as such instead of "unplanned".
CREATE OR REPLACE VIEW plan_vs_actual AS
SELECT coalesce(p.test_id, r.test_id) AS test_id,
       p.planned_run_id, r.run_id,
       CASE
         WHEN r.run_id IS NULL AND p.status = 'cancelled' THEN 'cancelled'
         WHEN r.run_id IS NULL                            THEN 'not_executed'
         WHEN p.planned_run_id IS NULL AND r.source = 'import' THEN 'imported'
         WHEN p.planned_run_id IS NULL                    THEN 'unplanned'
         WHEN p.driver_id IS DISTINCT FROM r.driver_id
           OR p.layout_id  <> r.layout_id
           OR p.setup_id IS DISTINCT FROM r.setup_id
           OR p.expected_laps IS DISTINCT FROM r.expected_laps THEN 'modified'
         ELSE 'as_planned'
       END AS outcome,
       p.driver_id AS planned_driver_id, r.driver_id AS actual_driver_id,
       p.setup_id  AS planned_setup_id,  r.setup_id  AS actual_setup_id
FROM planned_run p
FULL JOIN run r ON r.planned_run_id = p.planned_run_id;
