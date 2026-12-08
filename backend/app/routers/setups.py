"""Setup story: immutable snapshots, copy-on-write changes, diffs."""
from fastapi import APIRouter, Depends, HTTPException

from ..db import get_conn
from ..schemas import SetupIn

router = APIRouter(tags=["setups"])


@router.post("/setups", status_code=201)
def create_setup(body: SetupIn, conn=Depends(get_conn)):
    """Create a snapshot. With a parent, the parent's values are copied and
    only the values in the body are overridden; a reason is then mandatory."""
    if body.parent_id is not None and not body.reason:
        raise HTTPException(422, "a derived setup needs a reason for the change")
    snap = conn.execute(
        """INSERT INTO setup_snapshot (vehicle_id, parent_id, name, reason)
           VALUES (%s, %s, %s, %s) RETURNING *""",
        (body.vehicle_id, body.parent_id, body.name, body.reason)).fetchone()
    sid = snap["snapshot_id"]
    if body.parent_id is not None:
        conn.execute(
            """INSERT INTO setup_value (snapshot_id, parameter_id, scope, corner, value)
               SELECT %s, parameter_id, scope, corner, value FROM setup_value
               WHERE snapshot_id = %s""", (sid, body.parent_id))
    for v in body.values:
        param = conn.execute(
            "SELECT parameter_id, scope, min_value, max_value FROM setup_parameter WHERE code = %s",
            (v.parameter,)).fetchone()
        if param is None:
            raise HTTPException(422, f"unknown setup parameter '{v.parameter}'")
        lo, hi = param["min_value"], param["max_value"]
        if (lo is not None and v.value < lo) or (hi is not None and v.value > hi):
            raise HTTPException(422, f"{v.parameter} = {v.value} outside [{lo}, {hi}]")
        conn.execute(
            """INSERT INTO setup_value (snapshot_id, parameter_id, scope, corner, value)
               VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (snapshot_id, parameter_id, corner)
               DO UPDATE SET value = EXCLUDED.value""",
            (sid, param["parameter_id"], param["scope"], v.corner, v.value))
    return get_setup(sid, conn)


@router.get("/setups/{snapshot_id}")
def get_setup(snapshot_id: int, conn=Depends(get_conn)):
    snap = conn.execute(
        "SELECT * FROM setup_snapshot WHERE snapshot_id = %s", (snapshot_id,)).fetchone()
    if snap is None:
        raise HTTPException(404, "setup not found")
    snap["values"] = conn.execute(
        """SELECT sp.code, sp.label, sp.category, sp.scope, sp.unit, sv.corner, sv.value
           FROM setup_value sv JOIN setup_parameter sp USING (parameter_id)
           WHERE sv.snapshot_id = %s ORDER BY sp.category, sp.code, sv.corner""",
        (snapshot_id,)).fetchall()
    return snap


@router.get("/setups/{a}/diff/{b}")
def diff_setups(a: int, b: int, conn=Depends(get_conn)):
    """Parameters whose value differs between two snapshots."""
    return conn.execute(
        """SELECT sp.code, sp.unit, coalesce(x.corner, y.corner) AS corner,
                  x.value AS value_a, y.value AS value_b
           FROM (SELECT * FROM setup_value WHERE snapshot_id = %(a)s) x
           FULL JOIN (SELECT * FROM setup_value WHERE snapshot_id = %(b)s) y
             ON x.parameter_id = y.parameter_id AND x.corner IS NOT DISTINCT FROM y.corner
           JOIN setup_parameter sp ON sp.parameter_id = coalesce(x.parameter_id, y.parameter_id)
           WHERE x.value IS DISTINCT FROM y.value
           ORDER BY sp.code, corner""", {"a": a, "b": b}).fetchall()


@router.get("/vehicles/{vehicle_id}/setup-story")
def setup_story(vehicle_id: int, test_id: int | None = None, conn=Depends(get_conn)):
    """Every run of the vehicle in time order, with what changed and why."""
    runs = conn.execute(
        """SELECT run_id, test_id, test_date, seq, started_at, driver, layout, setup_id, best_lap_ms
           FROM run_summary WHERE vehicle_id = %s
             AND (%s::int IS NULL OR test_id = %s)
           ORDER BY started_at""", (vehicle_id, test_id, test_id)).fetchall()
    changes = conn.execute(
        """SELECT sc.* FROM setup_change sc JOIN run r USING (run_id)
           WHERE r.vehicle_id = %s ORDER BY parameter, corner""", (vehicle_id,)).fetchall()
    by_run: dict[int, list] = {}
    for c in changes:
        by_run.setdefault(c["run_id"], []).append(c)
    for r in runs:
        r["changes"] = by_run.get(r["run_id"], [])
    return runs
