"""Test fixtures: a throw-away database, migrated with Alembic, holding a small
hand-made dataset whose expected mileage and lap times are known exactly."""
import os
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

TEST_DB = "tdm_test"
BASE_URL = os.environ.get("DATABASE_URL", "postgresql://tdm:tdm@localhost:5432/tdm")
TEST_URL = BASE_URL.rsplit("/", 1)[0] + "/" + TEST_DB
os.environ["DATABASE_URL"] = TEST_URL  # before the app is imported
BACKEND = Path(__file__).resolve().parent.parent


def _recreate_database() -> None:
    admin = BASE_URL.rsplit("/", 1)[0] + "/postgres"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        c.execute(f"CREATE DATABASE {TEST_DB}")
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND,
                   env={**os.environ, "DATABASE_URL": TEST_URL}, check=True, capture_output=True)


FIXTURE_SQL = """
SET search_path = tdm;
INSERT INTO season (name, start_date, end_date) OVERRIDING SYSTEM VALUE VALUES
  ('2025/26', '2025-09-01', '2026-08-31'), ('2026/27', '2026-09-01', '2027-08-31');
INSERT INTO vehicle (vehicle_id, code, name, powertrain, first_season_id) OVERRIDING SYSTEM VALUE VALUES
  (1, 'CAR-A', 'Car A', 'electric', 1), (2, 'CAR-B', 'Car B', 'electric', 2);
INSERT INTO person (person_id, full_name) OVERRIDING SYSTEM VALUE VALUES
  (1, 'Driver X'), (2, 'Driver Y'), (3, 'Engineer Z');
INSERT INTO driver VALUES (1, 60), (2, 70);
INSERT INTO track_location (location_id, name) OVERRIDING SYSTEM VALUE VALUES (1, 'Test Track');
INSERT INTO track_layout (layout_id, location_id, name, activity, lap_length_m, length_verified)
  OVERRIDING SYSTEM VALUE VALUES (1, 1, 'Endurance', 'endurance', 1000, true),
                                 (2, 1, 'Skidpad', 'skidpad', 57.3, true);
INSERT INTO tire_compound (compound_id, manufacturer, name, condition) OVERRIDING SYSTEM VALUE
  VALUES (1, 'Brand', 'Soft', 'dry'), (2, 'Brand', 'Hard', 'dry');
INSERT INTO tire_set (tire_set_id, compound_id, label) OVERRIDING SYSTEM VALUE
  VALUES (1, 1, 'SOFT-1'), (2, 2, 'HARD-1');
INSERT INTO tire VALUES ('T-S1-FL', 1, 'FL'), ('T-S1-FR', 1, 'FR'), ('T-S1-RL', 1, 'RL'), ('T-S1-RR', 1, 'RR');
INSERT INTO setup_parameter (parameter_id, code, label, category, scope, unit, min_value, max_value)
  OVERRIDING SYSTEM VALUE VALUES
  (1, 'spring_rate', 'Spring rate', 'suspension', 'corner', 'N/mm', 10, 120),
  (2, 'power_limit', 'Power limit', 'control', 'vehicle', 'kW', 0, 80);
INSERT INTO setup_snapshot (snapshot_id, vehicle_id, name, created_at) OVERRIDING SYSTEM VALUE VALUES
  (1, 1, 'Baseline A', '2026-09-01'), (3, 2, 'Baseline B', '2026-09-01');
INSERT INTO setup_value VALUES (1, 1, 'corner', 'FL', 40), (1, 1, 'corner', 'FR', 40),
  (1, 1, 'corner', 'RL', 45), (1, 1, 'corner', 'RR', 45), (1, 2, 'vehicle', NULL, 80),
  (3, 2, 'vehicle', NULL, 80);
INSERT INTO setup_snapshot (snapshot_id, vehicle_id, parent_id, reason, created_at)
  OVERRIDING SYSTEM VALUE VALUES (2, 1, 1, 'Understeer', '2026-10-01 11:00+01');
INSERT INTO setup_value SELECT 2, parameter_id, scope, corner, value FROM setup_value WHERE snapshot_id = 1;
UPDATE setup_value SET value = 50 WHERE snapshot_id = 2 AND corner IN ('FL', 'FR');
INSERT INTO test_objective (objective_id, season_id, title, priority, desired_repetitions)
  OVERRIDING SYSTEM VALUE VALUES (1, 2, 'Balance', 1, 2);

-- Test 1: car A, season 2026/27, two planned runs, one cancelled, one unplanned
INSERT INTO test (test_id, season_id, vehicle_id, location_id, test_date, status)
  OVERRIDING SYSTEM VALUE VALUES (1, 2, 1, 1, '2026-10-01', 'completed');
INSERT INTO planned_run (planned_run_id, test_id, seq, layout_id, driver_id, expected_laps, setup_id, status)
  OVERRIDING SYSTEM VALUE VALUES (1, 1, 1, 1, 1, 3, 1, 'planned'), (2, 1, 2, 1, 1, 3, 1, 'planned'),
                                 (3, 1, 3, 2, 2, 4, 1, 'cancelled');
INSERT INTO run (run_id, test_id, vehicle_id, planned_run_id, seq, layout_id, driver_id, setup_id,
                 tire_set_id, started_at, ambient_temp_c, asphalt_temp_c, expected_laps)
  OVERRIDING SYSTEM VALUE VALUES
  (1, 1, 1, 1, 1, 1, 1, 1, 1, '2026-10-01 10:00+01', 20, 35, 3),   -- as planned
  (2, 1, 1, 2, 2, 1, 2, 2, 2, '2026-10-01 11:30+01', 22, 42, 3),   -- driver and setup changed
  (3, 1, 1, NULL, 3, 2, 1, 2, 1, '2026-10-01 14:00+01', 24, 38, 2); -- unplanned
INSERT INTO run_objective VALUES (1, 1), (3, 1);
-- run 1: 3 laps x 1000 m, lap 1 invalid (out-lap), lap 3 with a 2 s penalty
INSERT INTO lap (run_id, lap_number, lap_time_ms, penalty_ms, is_valid) VALUES
  (1, 1, 75000, 0, false), (1, 2, 66000, 0, true), (1, 3, 65000, 2000, true),
  (2, 1, 64000, 0, true), (2, 2, 64500, 0, true),
  (3, 1, 5200, 0, true), (3, 2, 5100, 0, true);

-- Test 2: car B, season 2026/27
INSERT INTO test (test_id, season_id, vehicle_id, location_id, test_date, status)
  OVERRIDING SYSTEM VALUE VALUES (2, 2, 2, 1, '2026-10-15', 'completed');
INSERT INTO run (run_id, test_id, vehicle_id, seq, layout_id, driver_id, setup_id, tire_set_id,
                 started_at, ambient_temp_c, asphalt_temp_c)
  OVERRIDING SYSTEM VALUE VALUES (4, 2, 2, 1, 1, 1, 3, 1, '2026-10-15 10:00+01', 25, 33);
INSERT INTO lap (run_id, lap_number, lap_time_ms) VALUES (4, 1, 70000), (4, 2, 69000);

-- Test 3: car A, previous season
INSERT INTO test (test_id, season_id, vehicle_id, location_id, test_date, status)
  OVERRIDING SYSTEM VALUE VALUES (3, 1, 1, 1, '2026-03-10', 'completed');
INSERT INTO run (run_id, test_id, vehicle_id, seq, layout_id, driver_id, setup_id, tire_set_id,
                 started_at, ambient_temp_c, asphalt_temp_c)
  OVERRIDING SYSTEM VALUE VALUES (5, 3, 1, 1, 1, 1, 1, 1, '2026-03-10 10:00+01', 15, 32);
INSERT INTO lap (run_id, lap_number, lap_time_ms) VALUES (5, 1, 68000);

-- explicit ids were used above: move every identity sequence past them
DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT table_name, column_name FROM information_schema.columns
           WHERE table_schema = 'tdm' AND is_identity = 'YES' LOOP
    EXECUTE format('SELECT setval(pg_get_serial_sequence(%L, %L), coalesce(max(%I), 0) + 1, false) FROM tdm.%I',
                   'tdm.' || r.table_name, r.column_name, r.column_name, r.table_name);
  END LOOP;
END $$;
"""


@pytest.fixture(scope="session")
def database():
    _recreate_database()
    with psycopg.connect(TEST_URL, autocommit=True) as c:
        c.execute(FIXTURE_SQL)
    return TEST_URL


@pytest.fixture
def db(database):
    """A connection whose changes are rolled back after the test."""
    with psycopg.connect(database, options="-c search_path=tdm") as conn:
        yield conn
        conn.rollback()


@pytest.fixture(scope="session")
def client(database):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c
