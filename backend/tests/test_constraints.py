"""The database itself must refuse impossible or inconsistent data."""
import psycopg
import pytest

Check = psycopg.errors.CheckViolation
FK = psycopg.errors.ForeignKeyViolation
Unique = psycopg.errors.UniqueViolation


def rejects(db, error, sql, args=()):
    with pytest.raises(error):
        with db.transaction():
            db.execute(sql, args)


def test_corner_parameter_requires_a_corner(db):
    rejects(db, Check, "INSERT INTO setup_value VALUES (1, 1, 'corner', NULL, 40)")


def test_vehicle_parameter_cannot_have_a_corner(db):
    rejects(db, Check, "INSERT INTO setup_value VALUES (3, 2, 'vehicle', 'FL', 80)")


def test_value_scope_must_match_the_parameter(db):
    # power_limit is a vehicle parameter: claiming it is per-corner breaks the composite FK
    rejects(db, FK, "INSERT INTO setup_value VALUES (3, 2, 'corner', 'FL', 80)")


def test_same_parameter_and_corner_only_once_per_snapshot(db):
    rejects(db, Unique, "INSERT INTO setup_value VALUES (1, 1, 'corner', 'FL', 41)")
    rejects(db, Unique, "INSERT INTO setup_value VALUES (1, 2, 'vehicle', NULL, 70)")


def test_run_cannot_use_a_setup_of_another_vehicle(db):
    rejects(db, FK, """INSERT INTO run (test_id, vehicle_id, seq, layout_id, driver_id, setup_id,
                                        started_at) VALUES (1, 1, 9, 1, 1, 3, now())""")


def test_run_vehicle_must_match_its_test(db):
    rejects(db, FK, """INSERT INTO run (test_id, vehicle_id, seq, layout_id, driver_id, setup_id,
                                        started_at) VALUES (1, 2, 9, 1, 1, 3, now())""")


def test_run_cannot_realise_a_plan_of_another_test(db):
    rejects(db, FK, """INSERT INTO run (test_id, vehicle_id, planned_run_id, seq, layout_id,
                                        driver_id, setup_id, started_at)
                       VALUES (2, 2, 3, 9, 1, 1, 3, now())""")


def test_a_plan_is_realised_at_most_once(db):
    rejects(db, Unique, """INSERT INTO run (test_id, vehicle_id, planned_run_id, seq, layout_id,
                                            driver_id, setup_id, started_at)
                           VALUES (1, 1, 1, 9, 1, 1, 1, now())""")


def test_setup_derives_only_from_the_same_vehicle(db):
    rejects(db, FK, "INSERT INTO setup_snapshot (vehicle_id, parent_id, reason) VALUES (2, 1, 'x')")


def test_derived_setup_needs_a_reason(db):
    rejects(db, Check, "INSERT INTO setup_snapshot (vehicle_id, parent_id) VALUES (1, 1)")


def test_setup_used_by_a_run_is_immutable(db):
    rejects(db, psycopg.errors.RaiseException,
            "UPDATE setup_value SET value = 99 WHERE snapshot_id = 1 AND corner = 'FL'")
    rejects(db, psycopg.errors.RaiseException, "DELETE FROM setup_value WHERE snapshot_id = 1")


@pytest.mark.parametrize("lap_ms, penalty_ms", [(0, 0), (-5, 0), (999, 0), (1_800_001, 0), (60000, -1)])
def test_impossible_lap_values(db, lap_ms, penalty_ms):
    rejects(db, Check, "INSERT INTO lap VALUES (1, 99, %s, %s, true)", (lap_ms, penalty_ms))


def test_lap_numbers_are_unique_per_run(db):
    rejects(db, Unique, "INSERT INTO lap VALUES (1, 1, 60000, 0, true)")


@pytest.mark.parametrize("length", [0, -10, 60000])
def test_impossible_track_length(db, length):
    rejects(db, Check, "INSERT INTO track_layout (location_id, name, activity, lap_length_m) "
                       "VALUES (1, 'x', 'autocross', %s)", (length,))


def test_duplicate_tire_serial(db):
    rejects(db, Unique, "INSERT INTO tire VALUES ('T-S1-FL', 2, 'FL')")


def test_one_tire_per_corner_in_a_set(db):
    rejects(db, Unique, "INSERT INTO tire VALUES ('NEW-1', 1, 'FL')")


def test_duplicate_tire_set_label(db):
    rejects(db, Unique, "INSERT INTO tire_set (compound_id, label) VALUES (1, 'SOFT-1')")


@pytest.mark.parametrize("column, value", [("ambient_temp_c", 70), ("asphalt_temp_c", 95),
                                           ("asphalt_temp_c", -30)])
def test_impossible_temperatures(db, column, value):
    rejects(db, Check, f"UPDATE run SET {column} = %s WHERE run_id = 1", (value,))


def test_run_cannot_end_before_it_starts(db):
    rejects(db, Check, "UPDATE run SET ended_at = started_at - interval '1 minute' WHERE run_id = 1")


def test_tire_pressure_range(db):
    db.execute("INSERT INTO measurement_session (session_id, run_id, phase, measured_at) "
               "OVERRIDING SYSTEM VALUE VALUES (900, 1, 'pre', now())")
    rejects(db, Check, "INSERT INTO tire_measurement (session_id, corner, pressure_kpa) "
                       "VALUES (900, 'FL', 900)")


def test_one_pre_and_one_post_session_per_run(db):
    db.execute("INSERT INTO measurement_session (run_id, phase, measured_at) VALUES (1, 'post', now())")
    rejects(db, Unique, "INSERT INTO measurement_session (run_id, phase, measured_at) "
                        "VALUES (1, 'post', now())")


def test_file_run_must_belong_to_the_file_test(db):
    rejects(db, FK, "INSERT INTO data_file (test_id, run_id, kind, file_name, storage_uri) "
                    "VALUES (2, 1, 'telemetry', 'a.mf4', 's3://x/a.mf4')")


def test_same_file_cannot_be_indexed_twice(db):
    sql = ("INSERT INTO data_file (test_id, kind, file_name, storage_uri, sha256) "
           "VALUES (1, 'telemetry', 'a.mf4', 's3://x/a.mf4', %s)")
    db.execute(sql, ("a" * 64,))
    rejects(db, Unique, sql, ("a" * 64,))


def test_season_dates_must_be_ordered(db):
    rejects(db, Check, "INSERT INTO season (name, start_date, end_date) "
                       "VALUES ('bad', '2027-01-01', '2026-01-01')")
