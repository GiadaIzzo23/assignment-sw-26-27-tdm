"""Runs: historical search, detail, laps and measurements."""
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import sql

from ..db import get_conn
from ..schemas import LapIn, MeasurementIn

router = APIRouter(prefix="/runs", tags=["runs"])

SORTABLE = {"started_at", "best_lap_ms", "asphalt_temp_c", "ambient_temp_c", "distance_m"}


@router.get("")
def search_runs(
    season_id: int | None = None,
    vehicle_id: int | None = None,
    driver_id: int | None = None,
    compound_id: int | None = None,
    tire_set_id: int | None = None,
    location_id: int | None = None,
    layout_id: int | None = None,
    activity: str | None = None,
    asphalt_min_c: Decimal | None = None,
    asphalt_max_c: Decimal | None = None,
    ambient_min_c: Decimal | None = None,
    ambient_max_c: Decimal | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    best_lap_max_ms: int | None = None,
    objective_id: int | None = None,
    param: str | None = Query(None, description="setup parameter code, e.g. spring_rate"),
    param_corner: Literal["FL", "FR", "RL", "RR"] | None = None,
    param_min: Decimal | None = None,
    param_max: Decimal | None = None,
    sort: str = "started_at",
    desc: bool = True,
    limit: int = Query(200, le=1000),
    conn=Depends(get_conn),
):
    """Multi-filter cross-test query. Every filter is optional and they combine
    with AND; values are always bound as parameters, never formatted into SQL."""
    where: list[sql.Composable] = []
    args: dict = {}

    def eq(column: str, value):
        if value is not None:
            where.append(sql.SQL("rs.{} = {}").format(sql.Identifier(column), sql.Placeholder(column)))
            args[column] = value

    for column, value in [("season_id", season_id), ("vehicle_id", vehicle_id),
                          ("driver_id", driver_id), ("compound_id", compound_id),
                          ("tire_set_id", tire_set_id), ("layout_id", layout_id)]:
        eq(column, value)
    if activity is not None:
        where.append(sql.SQL("rs.activity = %(activity)s::activity_t"))
        args["activity"] = activity

    conditions = {
        "location_id": (location_id, "rs.location_id = %(location_id)s"),
        "asphalt_min_c": (asphalt_min_c, "rs.asphalt_temp_c >= %(asphalt_min_c)s"),
        "asphalt_max_c": (asphalt_max_c, "rs.asphalt_temp_c <= %(asphalt_max_c)s"),
        "ambient_min_c": (ambient_min_c, "rs.ambient_temp_c >= %(ambient_min_c)s"),
        "ambient_max_c": (ambient_max_c, "rs.ambient_temp_c <= %(ambient_max_c)s"),
        "date_from": (date_from, "rs.test_date >= %(date_from)s"),
        "date_to": (date_to, "rs.test_date <= %(date_to)s"),
        "best_lap_max_ms": (best_lap_max_ms, "rs.best_lap_ms <= %(best_lap_max_ms)s"),
        "objective_id": (objective_id,
                         "EXISTS (SELECT 1 FROM run_objective ro WHERE ro.run_id = rs.run_id"
                         " AND ro.objective_id = %(objective_id)s)"),
    }
    for name, (value, cond) in conditions.items():
        if value is not None:
            where.append(sql.SQL(cond))
            args[name] = value

    if param is not None:
        where.append(sql.SQL(
            """EXISTS (SELECT 1 FROM setup_value sv JOIN setup_parameter sp USING (parameter_id)
                       WHERE sv.snapshot_id = rs.setup_id AND sp.code = %(param)s
                         AND (%(param_corner)s::corner_t IS NULL OR sv.corner = %(param_corner)s::corner_t)
                         AND (%(param_min)s::numeric IS NULL OR sv.value >= %(param_min)s)
                         AND (%(param_max)s::numeric IS NULL OR sv.value <= %(param_max)s))"""))
        args |= {"param": param, "param_corner": param_corner,
                 "param_min": param_min, "param_max": param_max}

    if sort not in SORTABLE:
        raise HTTPException(422, f"sort must be one of {sorted(SORTABLE)}")
    query = sql.SQL("SELECT rs.* FROM run_summary rs {where} ORDER BY {sort} {dir} NULLS LAST LIMIT {limit}").format(
        where=sql.SQL("WHERE ") + sql.SQL(" AND ").join(where) if where else sql.SQL(""),
        sort=sql.Identifier(sort),
        dir=sql.SQL("DESC" if desc else "ASC"),
        limit=sql.Literal(limit),
    )
    return conn.execute(query, args).fetchall()


@router.get("/{run_id}")
def get_run(run_id: int, conn=Depends(get_conn)):
    run = conn.execute("SELECT * FROM run_summary WHERE run_id = %s", (run_id,)).fetchone()
    if run is None:
        raise HTTPException(404, "run not found")
    q = lambda s: conn.execute(s, (run_id,)).fetchall()  # noqa: E731
    run["laps"] = q("SELECT * FROM lap WHERE run_id = %s ORDER BY lap_number")
    run["setup"] = conn.execute(
        """SELECT sp.code, sp.label, sp.category, sp.unit, sv.corner, sv.value
           FROM setup_value sv JOIN setup_parameter sp USING (parameter_id)
           WHERE sv.snapshot_id = %s ORDER BY sp.category, sp.code, sv.corner""",
        (run["setup_id"],)).fetchall()
    run["setup_changes"] = q(
        "SELECT * FROM setup_change WHERE run_id = %s ORDER BY parameter, corner")
    run["measurements"] = q(
        """SELECT ms.phase, ms.measured_at,
                  (SELECT json_agg(tm ORDER BY tm.corner) FROM tire_measurement tm
                    WHERE tm.session_id = ms.session_id) AS tires,
                  (SELECT json_agg(am ORDER BY am.corner) FROM alignment_measurement am
                    WHERE am.session_id = ms.session_id) AS alignment
           FROM measurement_session ms WHERE ms.run_id = %s ORDER BY ms.phase""")
    run["files"] = q("SELECT * FROM data_file WHERE run_id = %s")
    run["objectives"] = q(
        """SELECT o.objective_id, o.title FROM run_objective
           JOIN test_objective o USING (objective_id) WHERE run_id = %s""")
    return run


@router.post("/{run_id}/laps", status_code=201)
def add_laps(run_id: int, laps: list[LapIn], conn=Depends(get_conn)):
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO lap (run_id, lap_number, lap_time_ms, penalty_ms, is_valid)
               VALUES (%s, %s, %s, %s, %s)""",
            [(run_id, l.lap_number, l.lap_time_ms, l.penalty_ms, l.is_valid) for l in laps])
    return conn.execute(
        "SELECT laps_completed, distance_m, best_lap_ms FROM run_summary WHERE run_id = %s",
        (run_id,)).fetchone()


@router.post("/{run_id}/measurements", status_code=201)
def add_measurement(run_id: int, body: MeasurementIn, conn=Depends(get_conn)):
    session = conn.execute(
        """INSERT INTO measurement_session (run_id, phase, measured_at, measured_by)
           VALUES (%s, %s, %s, %s) RETURNING session_id""",
        (run_id, body.phase, body.measured_at, body.measured_by)).fetchone()
    sid = session["session_id"]
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO tire_measurement VALUES (%s, %s, %s, %s, %s, %s)""",
            [(sid, t.corner, t.pressure_kpa, t.temp_outer_c, t.temp_center_c, t.temp_inner_c)
             for t in body.tires])
        cur.executemany(
            "INSERT INTO alignment_measurement VALUES (%s, %s, %s, %s)",
            [(sid, a.corner, a.camber_deg, a.toe_deg) for a in body.alignment])
    return {"session_id": sid}
