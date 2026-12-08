-- =====================================================================
-- Test Data Manager — relational schema (PostgreSQL 16)
-- Units: SI unless the column suffix says otherwise.
--   _m  metres     _ms milliseconds   _c  degrees Celsius
--   _kpa kilopascal _deg degrees       _kg kilograms   _kw kilowatt
--   _kwh kilowatt-hour  _nm newton-metre  _n_per_mm spring rate
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS tdm;
SET search_path = tdm;

-- ---------------------------------------------------------------------
-- Enumerations: closed vocabularies that the domain fixes.
-- ---------------------------------------------------------------------
CREATE TYPE corner_t        AS ENUM ('FL', 'FR', 'RL', 'RR');
CREATE TYPE param_scope_t   AS ENUM ('vehicle', 'corner');
CREATE TYPE activity_t      AS ENUM ('skidpad', 'acceleration', 'autocross',
                                     'endurance', 'brake_test', 'free_practice');
CREATE TYPE test_status_t   AS ENUM ('planned', 'in_progress', 'completed', 'cancelled');
CREATE TYPE run_status_t    AS ENUM ('completed', 'aborted');
CREATE TYPE planned_status_t AS ENUM ('planned', 'cancelled');
CREATE TYPE measure_phase_t AS ENUM ('pre', 'post');
CREATE TYPE file_kind_t     AS ENUM ('telemetry', 'can_log', 'video', 'setup_sheet',
                                     'report', 'other');

-- ---------------------------------------------------------------------
-- Context entities
-- ---------------------------------------------------------------------
CREATE TABLE season (
    season_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name        text NOT NULL UNIQUE,                 -- e.g. "2026/27"
    start_date  date NOT NULL,
    end_date    date NOT NULL,
    CHECK (end_date > start_date)
);

CREATE TABLE vehicle (
    vehicle_id  smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code        text NOT NULL UNIQUE,                 -- e.g. "RG26"
    name        text NOT NULL,
    powertrain  text NOT NULL CHECK (powertrain IN ('electric', 'combustion')),
    first_season_id smallint NOT NULL REFERENCES season
);

CREATE TABLE person (
    person_id   integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name   text NOT NULL,
    email       text UNIQUE
);

-- A driver is a person with a driver profile (weight matters for corner weights).
CREATE TABLE driver (
    person_id   integer PRIMARY KEY REFERENCES person,
    weight_kg   numeric(5,1) CHECK (weight_kg BETWEEN 30 AND 150)
);

CREATE TABLE track_location (
    location_id smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name        text NOT NULL UNIQUE,
    city        text,
    country     text
);

CREATE TABLE track_layout (
    layout_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_id smallint NOT NULL REFERENCES track_location,
    name        text NOT NULL,
    activity    activity_t NOT NULL,
    lap_length_m numeric(7,1) NOT NULL CHECK (lap_length_m > 0 AND lap_length_m <= 50000),
    length_verified boolean NOT NULL DEFAULT false,
    UNIQUE (location_id, name)
);

-- ---------------------------------------------------------------------
-- Objectives and tests
-- ---------------------------------------------------------------------
CREATE TABLE test_objective (
    objective_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    season_id    smallint NOT NULL REFERENCES season,
    title        text NOT NULL,
    description  text,
    priority     smallint NOT NULL CHECK (priority BETWEEN 1 AND 5),   -- 1 = highest
    desired_repetitions smallint NOT NULL DEFAULT 1 CHECK (desired_repetitions > 0),
    UNIQUE (season_id, title)
);

CREATE TABLE test (
    test_id     integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    season_id   smallint NOT NULL REFERENCES season,
    vehicle_id  smallint NOT NULL REFERENCES vehicle,
    location_id smallint NOT NULL REFERENCES track_location,
    test_date   date NOT NULL,
    status      test_status_t NOT NULL DEFAULT 'planned',
    problems    text,
    conclusions text,
    UNIQUE (vehicle_id, location_id, test_date),
    UNIQUE (test_id, vehicle_id)            -- target for composite FKs
);

CREATE TABLE test_objective_link (
    test_id      integer REFERENCES test ON DELETE CASCADE,
    objective_id integer REFERENCES test_objective,
    PRIMARY KEY (test_id, objective_id)
);

-- ---------------------------------------------------------------------
-- Setup story: parameter catalogue + immutable snapshots
-- ---------------------------------------------------------------------
CREATE TABLE setup_parameter (
    parameter_id smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code        text NOT NULL UNIQUE,         -- e.g. "spring_rate"
    label       text NOT NULL,
    category    text NOT NULL CHECK (category IN
                 ('suspension', 'alignment', 'weight', 'aero', 'control', 'powertrain')),
    scope       param_scope_t NOT NULL,       -- one value per vehicle or per corner
    unit        text NOT NULL,                -- documented SI unit
    min_value   numeric,
    max_value   numeric,
    CHECK (min_value IS NULL OR max_value IS NULL OR min_value < max_value),
    UNIQUE (parameter_id, scope)              -- target for composite FK
);

-- A snapshot is a complete, immutable setup. Changing anything creates a
-- new snapshot whose parent is the previous one, with the reason.
-- A snapshot with a name is a reusable configuration ("Endurance baseline").
CREATE TABLE setup_snapshot (
    snapshot_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vehicle_id  smallint NOT NULL REFERENCES vehicle,
    parent_id   integer,
    name        text,
    reason      text,                          -- why it differs from the parent
    created_at  timestamptz NOT NULL DEFAULT now(),
    created_by  integer REFERENCES person,
    UNIQUE (vehicle_id, name),
    UNIQUE (snapshot_id, vehicle_id),
    -- a setup can only derive from a setup of the same vehicle
    FOREIGN KEY (parent_id, vehicle_id) REFERENCES setup_snapshot (snapshot_id, vehicle_id),
    CHECK (parent_id IS NULL OR reason IS NOT NULL)
);

CREATE TABLE setup_value (
    snapshot_id  integer NOT NULL REFERENCES setup_snapshot ON DELETE CASCADE,
    parameter_id smallint NOT NULL,
    scope        param_scope_t NOT NULL,
    corner       corner_t,
    value        numeric NOT NULL,
    FOREIGN KEY (parameter_id, scope) REFERENCES setup_parameter (parameter_id, scope),
    -- a vehicle-level parameter has no corner, a corner parameter must have one
    CHECK ((scope = 'vehicle') = (corner IS NULL)),
    UNIQUE NULLS NOT DISTINCT (snapshot_id, parameter_id, corner)
);

-- ---------------------------------------------------------------------
-- Tyres
-- ---------------------------------------------------------------------
CREATE TABLE tire_compound (
    compound_id  smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    manufacturer text NOT NULL,
    name         text NOT NULL,
    condition    text NOT NULL CHECK (condition IN ('dry', 'wet')),
    UNIQUE (manufacturer, name)
);

CREATE TABLE tire_set (
    tire_set_id  integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    compound_id  smallint NOT NULL REFERENCES tire_compound,
    label        text NOT NULL UNIQUE,          -- painted set code, e.g. "S-07"
    acquired_on  date,
    retired_on   date,
    CHECK (retired_on IS NULL OR retired_on >= acquired_on)
);

CREATE TABLE tire (
    serial       text PRIMARY KEY,              -- physical DOT/barcode: no duplicates
    tire_set_id  integer NOT NULL REFERENCES tire_set,
    corner       corner_t NOT NULL,
    UNIQUE (tire_set_id, corner)
);

-- ---------------------------------------------------------------------
-- Planned runs vs. actual runs
-- ---------------------------------------------------------------------
CREATE TABLE planned_run (
    planned_run_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    test_id      integer NOT NULL REFERENCES test ON DELETE CASCADE,
    seq          smallint NOT NULL CHECK (seq > 0),
    layout_id    smallint NOT NULL REFERENCES track_layout,
    driver_id    integer REFERENCES driver,
    planned_start time,
    target_lap_time_ms integer CHECK (target_lap_time_ms > 0),
    expected_laps smallint NOT NULL CHECK (expected_laps > 0),
    energy_limit_kwh numeric(5,2) CHECK (energy_limit_kwh > 0),
    setup_id     integer REFERENCES setup_snapshot,
    status       planned_status_t NOT NULL DEFAULT 'planned',
    notes        text,
    UNIQUE (test_id, seq),
    UNIQUE (planned_run_id, test_id)
);

CREATE TABLE run (
    run_id       integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    test_id      integer NOT NULL,
    vehicle_id   smallint NOT NULL,              -- copied from test, enforced below
    planned_run_id integer UNIQUE,               -- NULL = unplanned run
    seq          smallint NOT NULL CHECK (seq > 0),
    layout_id    smallint NOT NULL REFERENCES track_layout,
    driver_id    integer NOT NULL REFERENCES driver,
    setup_id     integer NOT NULL,
    tire_set_id  integer REFERENCES tire_set,
    started_at   timestamptz NOT NULL,
    ended_at     timestamptz,
    ambient_temp_c numeric(4,1) CHECK (ambient_temp_c BETWEEN -20 AND 55),
    asphalt_temp_c numeric(4,1) CHECK (asphalt_temp_c BETWEEN -20 AND 80),
    expected_laps smallint CHECK (expected_laps > 0),
    status       run_status_t NOT NULL DEFAULT 'completed',
    notes        text,
    UNIQUE (test_id, seq),
    UNIQUE (run_id, test_id),
    CHECK (ended_at IS NULL OR ended_at > started_at),
    -- run belongs to its test's vehicle, its plan to the same test,
    -- and its setup to the same vehicle
    FOREIGN KEY (test_id, vehicle_id) REFERENCES test (test_id, vehicle_id) ON DELETE CASCADE,
    FOREIGN KEY (planned_run_id, test_id) REFERENCES planned_run (planned_run_id, test_id),
    FOREIGN KEY (setup_id, vehicle_id) REFERENCES setup_snapshot (snapshot_id, vehicle_id)
);

CREATE TABLE run_objective (
    run_id       integer REFERENCES run ON DELETE CASCADE,
    objective_id integer REFERENCES test_objective,
    PRIMARY KEY (run_id, objective_id)
);

-- ---------------------------------------------------------------------
-- Laps
-- ---------------------------------------------------------------------
CREATE TABLE lap (
    run_id       integer NOT NULL REFERENCES run ON DELETE CASCADE,
    lap_number   smallint NOT NULL CHECK (lap_number > 0),
    lap_time_ms  integer NOT NULL CHECK (lap_time_ms BETWEEN 1000 AND 1800000),
    penalty_ms   integer NOT NULL DEFAULT 0 CHECK (penalty_ms >= 0),
    is_valid     boolean NOT NULL DEFAULT true,   -- false: out-lap, off-track, DNF
    total_time_ms integer GENERATED ALWAYS AS (lap_time_ms + penalty_ms) STORED,
    PRIMARY KEY (run_id, lap_number)
);

-- ---------------------------------------------------------------------
-- Pre/post-run measurements
-- ---------------------------------------------------------------------
CREATE TABLE measurement_session (
    session_id   integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id       integer NOT NULL REFERENCES run ON DELETE CASCADE,
    phase        measure_phase_t NOT NULL,
    measured_at  timestamptz NOT NULL,
    measured_by  integer REFERENCES person,
    UNIQUE (run_id, phase)
);

CREATE TABLE tire_measurement (
    session_id   integer REFERENCES measurement_session ON DELETE CASCADE,
    corner       corner_t,
    pressure_kpa numeric(5,1) CHECK (pressure_kpa BETWEEN 30 AND 300),
    temp_outer_c  numeric(4,1) CHECK (temp_outer_c  BETWEEN -20 AND 200),
    temp_center_c numeric(4,1) CHECK (temp_center_c BETWEEN -20 AND 200),
    temp_inner_c  numeric(4,1) CHECK (temp_inner_c  BETWEEN -20 AND 200),
    PRIMARY KEY (session_id, corner)
);

CREATE TABLE alignment_measurement (
    session_id   integer REFERENCES measurement_session ON DELETE CASCADE,
    corner       corner_t,
    camber_deg   numeric(4,2) CHECK (camber_deg BETWEEN -10 AND 10),
    toe_deg      numeric(4,2) CHECK (toe_deg BETWEEN -5 AND 5),
    PRIMARY KEY (session_id, corner)
);

-- ---------------------------------------------------------------------
-- Telemetry / log file index
-- ---------------------------------------------------------------------
CREATE TABLE data_file (
    file_id      integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    test_id      integer NOT NULL REFERENCES test ON DELETE CASCADE,
    run_id       integer,
    kind         file_kind_t NOT NULL,
    file_name    text NOT NULL,
    storage_uri  text NOT NULL,                 -- s3://..., nas://..., file://...
    size_bytes   bigint CHECK (size_bytes >= 0),
    sha256       char(64) UNIQUE,               -- same file never indexed twice
    recorded_at  timestamptz,
    metadata     jsonb NOT NULL DEFAULT '{}',   -- logger id, sample rate, channels...
    FOREIGN KEY (run_id, test_id) REFERENCES run (run_id, test_id)
);

-- ---------------------------------------------------------------------
-- Test-day stations ("postazioni")
-- ---------------------------------------------------------------------
CREATE TABLE station (
    station_id   smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name         text NOT NULL UNIQUE,          -- "Telemetry desk", "Pit wall"
    description  text
);

CREATE TABLE station_role (
    role_id      smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    station_id   smallint NOT NULL REFERENCES station,
    name         text NOT NULL,                 -- "Data engineer", "Radio"
    UNIQUE (station_id, name)
);

CREATE TABLE station_assignment (
    test_id      integer REFERENCES test ON DELETE CASCADE,
    role_id      smallint REFERENCES station_role,
    person_id    integer REFERENCES person,
    position_note text,                         -- where the station is on site
    PRIMARY KEY (test_id, role_id, person_id)
);

-- =====================================================================
-- Derived data: views, never stored by hand
-- =====================================================================

-- Distance of each run: every lap driven counts, valid or not.
CREATE VIEW run_distance AS
SELECT r.run_id, r.test_id, r.vehicle_id, r.driver_id, t.season_id,
       count(l.lap_number)                         AS laps_completed,
       count(l.lap_number) * tl.lap_length_m       AS distance_m
FROM run r
JOIN test t          USING (test_id)
JOIN track_layout tl USING (layout_id)
LEFT JOIN lap l      USING (run_id)
GROUP BY r.run_id, t.season_id, tl.lap_length_m;

CREATE VIEW vehicle_mileage AS
SELECT vehicle_id,
       sum(distance_m) / 1000.0 AS lifetime_km
FROM run_distance GROUP BY vehicle_id;

CREATE VIEW driver_mileage AS
SELECT driver_id, season_id, sum(distance_m) / 1000.0 AS season_km
FROM run_distance GROUP BY driver_id, season_id;

CREATE VIEW best_lap AS
SELECT DISTINCT ON (run_id) run_id, lap_number, total_time_ms
FROM lap WHERE is_valid
ORDER BY run_id, total_time_ms, lap_number;

-- Plan vs. reality, one row per planned or unplanned run.
CREATE VIEW plan_vs_actual AS
SELECT coalesce(p.test_id, r.test_id) AS test_id,
       p.planned_run_id, r.run_id,
       CASE
         WHEN r.run_id IS NULL AND p.status = 'cancelled' THEN 'cancelled'
         WHEN r.run_id IS NULL                            THEN 'not_executed'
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

-- Setup story: what changed between each run and the previous run of the same vehicle.
CREATE VIEW setup_change AS
WITH ordered AS (
    SELECT run_id, vehicle_id, setup_id, started_at,
           lag(setup_id) OVER (PARTITION BY vehicle_id ORDER BY started_at) AS prev_setup_id
    FROM run
)
SELECT o.run_id, o.prev_setup_id, o.setup_id, sp.code AS parameter, sp.unit,
       coalesce(cur.corner, prev.corner) AS corner,
       prev.value AS old_value, cur.value AS new_value,
       s.reason, s.created_at AS changed_at
FROM ordered o
JOIN setup_snapshot s ON s.snapshot_id = o.setup_id
JOIN setup_value cur  ON cur.snapshot_id = o.setup_id
LEFT JOIN setup_value prev
       ON prev.snapshot_id = o.prev_setup_id
      AND prev.parameter_id = cur.parameter_id
      AND prev.corner IS NOT DISTINCT FROM cur.corner
JOIN setup_parameter sp ON sp.parameter_id = coalesce(cur.parameter_id, prev.parameter_id)
WHERE o.prev_setup_id IS NOT NULL
  AND o.prev_setup_id <> o.setup_id
  AND cur.value IS DISTINCT FROM prev.value;

-- One row per run with everything the historical search filters on.
CREATE VIEW run_summary AS
SELECT r.run_id, r.test_id, t.season_id, s.name AS season, t.test_date,
       r.vehicle_id, v.code AS vehicle,
       r.driver_id, p.full_name AS driver,
       r.layout_id, tl.name AS layout, tl.activity, loc.location_id, loc.name AS location,
       r.tire_set_id, ts.label AS tire_set, tc.compound_id,
       tc.manufacturer || ' ' || tc.name AS compound,
       r.setup_id, r.seq, r.started_at, r.status,
       r.ambient_temp_c, r.asphalt_temp_c, r.expected_laps,
       rd.laps_completed, rd.distance_m,
       bl.total_time_ms AS best_lap_ms
FROM run r
JOIN test t            ON t.test_id = r.test_id
JOIN season s          ON s.season_id = t.season_id
JOIN vehicle v         ON v.vehicle_id = r.vehicle_id
JOIN person p          ON p.person_id = r.driver_id
JOIN track_layout tl   ON tl.layout_id = r.layout_id
JOIN track_location loc ON loc.location_id = tl.location_id
LEFT JOIN tire_set ts  ON ts.tire_set_id = r.tire_set_id
LEFT JOIN tire_compound tc ON tc.compound_id = ts.compound_id
JOIN run_distance rd   ON rd.run_id = r.run_id
LEFT JOIN best_lap bl  ON bl.run_id = r.run_id;

-- How far each seasonal objective is from its desired repetitions.
CREATE VIEW objective_coverage AS
SELECT o.objective_id, o.season_id, o.title, o.priority, o.desired_repetitions,
       count(DISTINCT ro.run_id) FILTER (WHERE r.status = 'completed') AS completed_runs,
       count(DISTINCT tol.test_id) AS linked_tests
FROM test_objective o
LEFT JOIN run_objective ro ON ro.objective_id = o.objective_id
LEFT JOIN run r            ON r.run_id = ro.run_id
LEFT JOIN test_objective_link tol ON tol.objective_id = o.objective_id
GROUP BY o.objective_id;

-- Snapshots are immutable once a run uses them.
CREATE FUNCTION forbid_used_snapshot_edit() RETURNS trigger AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM tdm.run WHERE setup_id = coalesce(OLD.snapshot_id, NEW.snapshot_id)) THEN
        RAISE EXCEPTION 'setup snapshot % is used by a run: create a new snapshot instead',
              coalesce(OLD.snapshot_id, NEW.snapshot_id);
    END IF;
    RETURN coalesce(NEW, OLD);
END $$ LANGUAGE plpgsql;

CREATE TRIGGER setup_value_immutable
BEFORE UPDATE OR DELETE ON setup_value
FOR EACH ROW EXECUTE FUNCTION forbid_used_snapshot_edit();
