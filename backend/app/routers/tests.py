"""Tests: the hub of a test day (plan, runs, files, stations)."""
from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb

from ..db import get_conn
from ..schemas import DataFileIn, PlannedRunIn, RunIn, TestIn, TestPatch

router = APIRouter(prefix="/tests", tags=["tests"])


@router.get("")
def list_tests(season_id: int | None = None, vehicle_id: int | None = None,
               conn=Depends(get_conn)):
    return conn.execute(
        """SELECT t.*, s.name AS season, v.code AS vehicle, l.name AS location,
                  count(rd.run_id) AS runs,
                  coalesce(sum(rd.distance_m), 0) / 1000.0 AS distance_km
           FROM test t
           JOIN season s USING (season_id)
           JOIN vehicle v ON v.vehicle_id = t.vehicle_id
           JOIN track_location l USING (location_id)
           LEFT JOIN run_distance rd ON rd.test_id = t.test_id
           WHERE (%(season)s::int IS NULL OR t.season_id = %(season)s)
             AND (%(vehicle)s::int IS NULL OR t.vehicle_id = %(vehicle)s)
           GROUP BY t.test_id, s.name, v.code, l.name
           ORDER BY t.test_date DESC""",
        {"season": season_id, "vehicle": vehicle_id},
    ).fetchall()


@router.post("", status_code=201)
def create_test(body: TestIn, conn=Depends(get_conn)):
    t = conn.execute(
        """INSERT INTO test (season_id, vehicle_id, location_id, test_date, status,
                             problems, conclusions)
           VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *""",
        (body.season_id, body.vehicle_id, body.location_id, body.test_date,
         body.status, body.problems, body.conclusions),
    ).fetchone()
    for oid in body.objective_ids:
        conn.execute("INSERT INTO test_objective_link VALUES (%s, %s)", (t["test_id"], oid))
    return t


@router.patch("/{test_id}")
def update_test(test_id: int, body: TestPatch, conn=Depends(get_conn)):
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(422, "nothing to update")
    sets = ", ".join(f"{k} = %({k})s" for k in fields)  # keys come from the model, not the user
    row = conn.execute(
        f"UPDATE test SET {sets} WHERE test_id = %(id)s RETURNING *", {**fields, "id": test_id}
    ).fetchone()
    if row is None:
        raise HTTPException(404, "test not found")
    return row


@router.get("/{test_id}")
def get_test(test_id: int, conn=Depends(get_conn)):
    test = conn.execute(
        """SELECT t.*, s.name AS season, v.code AS vehicle, l.name AS location
           FROM test t JOIN season s USING (season_id)
           JOIN vehicle v ON v.vehicle_id = t.vehicle_id
           JOIN track_location l USING (location_id)
           WHERE t.test_id = %s""", (test_id,)).fetchone()
    if test is None:
        raise HTTPException(404, "test not found")
    q = lambda sql: conn.execute(sql, (test_id,)).fetchall()  # noqa: E731
    test["objectives"] = q(
        """SELECT o.objective_id, o.title, o.priority FROM test_objective_link
           JOIN test_objective o USING (objective_id) WHERE test_id = %s ORDER BY o.priority""")
    test["planned_runs"] = q(
        """SELECT pr.*, p.full_name AS driver, tl.name AS layout FROM planned_run pr
           JOIN track_layout tl USING (layout_id)
           LEFT JOIN person p ON p.person_id = pr.driver_id
           WHERE test_id = %s ORDER BY seq""")
    test["runs"] = q("SELECT * FROM run_summary WHERE test_id = %s ORDER BY seq")
    test["plan_vs_actual"] = q(
        "SELECT * FROM plan_vs_actual WHERE test_id = %s ORDER BY planned_run_id NULLS LAST, run_id")
    test["files"] = q("SELECT * FROM data_file WHERE test_id = %s ORDER BY recorded_at")
    test["stations"] = q(
        """SELECT s.name AS station, r.name AS role, p.full_name AS person, a.position_note
           FROM station_assignment a JOIN station_role r USING (role_id)
           JOIN station s USING (station_id) JOIN person p USING (person_id)
           WHERE a.test_id = %s ORDER BY s.name, r.name""")
    test["distance_km"] = sum(float(r["distance_m"]) for r in test["runs"]) / 1000
    return test


@router.post("/{test_id}/planned-runs", status_code=201)
def add_planned_run(test_id: int, body: PlannedRunIn, conn=Depends(get_conn)):
    return conn.execute(
        """INSERT INTO planned_run (test_id, seq, layout_id, driver_id, planned_start,
               target_lap_time_ms, expected_laps, energy_limit_kwh, setup_id, notes)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *""",
        (test_id, body.seq, body.layout_id, body.driver_id, body.planned_start,
         body.target_lap_time_ms, body.expected_laps, body.energy_limit_kwh,
         body.setup_id, body.notes),
    ).fetchone()


@router.post("/{test_id}/planned-runs/{planned_run_id}/cancel")
def cancel_planned_run(test_id: int, planned_run_id: int, conn=Depends(get_conn)):
    row = conn.execute(
        """UPDATE planned_run SET status = 'cancelled'
           WHERE test_id = %s AND planned_run_id = %s RETURNING *""",
        (test_id, planned_run_id)).fetchone()
    if row is None:
        raise HTTPException(404, "planned run not found")
    return row


@router.post("/{test_id}/runs", status_code=201)
def add_run(test_id: int, body: RunIn, conn=Depends(get_conn)):
    # vehicle_id is copied from the test; the composite FKs then guarantee
    # that the setup and the planned run belong to the same vehicle and test.
    run = conn.execute(
        """INSERT INTO run (test_id, vehicle_id, planned_run_id, seq, layout_id, driver_id,
               setup_id, tire_set_id, started_at, ended_at, ambient_temp_c, asphalt_temp_c,
               expected_laps, status, notes)
           SELECT %s, t.vehicle_id, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
           FROM test t WHERE t.test_id = %s
           RETURNING *""",
        (test_id, body.planned_run_id, body.seq, body.layout_id, body.driver_id,
         body.setup_id, body.tire_set_id, body.started_at, body.ended_at,
         body.ambient_temp_c, body.asphalt_temp_c, body.expected_laps, body.status,
         body.notes, test_id),
    ).fetchone()
    if run is None:
        raise HTTPException(404, "test not found")
    for oid in body.objective_ids:
        conn.execute("INSERT INTO run_objective VALUES (%s, %s)", (run["run_id"], oid))
    return run


@router.post("/{test_id}/files", status_code=201)
def add_file(test_id: int, body: DataFileIn, conn=Depends(get_conn)):
    return conn.execute(
        """INSERT INTO data_file (test_id, run_id, kind, file_name, storage_uri,
               size_bytes, sha256, recorded_at, metadata)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *""",
        (test_id, body.run_id, body.kind, body.file_name, body.storage_uri,
         body.size_bytes, body.sha256, body.recorded_at, Jsonb(body.metadata)),
    ).fetchone()
