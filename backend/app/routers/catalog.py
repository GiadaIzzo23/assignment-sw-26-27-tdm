"""Reusable reference data: seasons, vehicles, drivers, tracks, tyres, parameters."""
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..db import get_conn

router = APIRouter(tags=["catalogue"])


@router.get("/seasons")
def seasons(conn=Depends(get_conn)):
    return conn.execute("SELECT * FROM season ORDER BY start_date DESC").fetchall()


@router.get("/seasons/{season_id}/objectives")
def objectives(season_id: int, conn=Depends(get_conn)):
    """Seasonal objectives with how many completed runs addressed them."""
    return conn.execute(
        "SELECT * FROM objective_coverage WHERE season_id = %s ORDER BY priority, title",
        (season_id,),
    ).fetchall()


@router.get("/vehicles")
def vehicles(conn=Depends(get_conn)):
    return conn.execute("SELECT * FROM vehicle ORDER BY vehicle_id").fetchall()


@router.get("/drivers")
def drivers(conn=Depends(get_conn)):
    return conn.execute(
        "SELECT d.person_id AS driver_id, p.full_name, d.weight_kg "
        "FROM driver d JOIN person p USING (person_id) ORDER BY p.full_name"
    ).fetchall()


@router.get("/locations")
def locations(conn=Depends(get_conn)):
    return conn.execute(
        """SELECT l.*, coalesce(json_agg(tl ORDER BY tl.name)
                         FILTER (WHERE tl.layout_id IS NOT NULL), '[]') AS layouts
           FROM track_location l LEFT JOIN track_layout tl USING (location_id)
           GROUP BY l.location_id ORDER BY l.name"""
    ).fetchall()


class LayoutIn(BaseModel):
    name: str
    activity: str
    lap_length_m: Decimal
    length_verified: bool = False


@router.post("/locations/{location_id}/layouts", status_code=201)
def add_layout(location_id: int, body: LayoutIn, conn=Depends(get_conn)):
    return conn.execute(
        """INSERT INTO track_layout (location_id, name, activity, lap_length_m, length_verified)
           VALUES (%s, %s, %s, %s, %s) RETURNING *""",
        (location_id, body.name, body.activity, body.lap_length_m, body.length_verified),
    ).fetchone()


@router.get("/tire-compounds")
def compounds(conn=Depends(get_conn)):
    return conn.execute("SELECT * FROM tire_compound ORDER BY manufacturer, name").fetchall()


@router.get("/tire-sets")
def tire_sets(conn=Depends(get_conn)):
    return conn.execute(
        """SELECT ts.*, tc.manufacturer || ' ' || tc.name AS compound,
                  json_object_agg(t.corner, t.serial) FILTER (WHERE t.serial IS NOT NULL) AS tires,
                  (SELECT coalesce(sum(distance_m), 0) FROM run_summary rs
                    WHERE rs.tire_set_id = ts.tire_set_id) / 1000.0 AS distance_km
           FROM tire_set ts JOIN tire_compound tc USING (compound_id)
           LEFT JOIN tire t USING (tire_set_id)
           GROUP BY ts.tire_set_id, tc.compound_id ORDER BY ts.label"""
    ).fetchall()


class TireSetIn(BaseModel):
    compound_id: int
    label: str
    tires: dict[str, str]  # corner -> serial


@router.post("/tire-sets", status_code=201)
def add_tire_set(body: TireSetIn, conn=Depends(get_conn)):
    if set(body.tires) != {"FL", "FR", "RL", "RR"}:
        raise HTTPException(422, "a tyre set needs exactly one tyre per corner")
    ts = conn.execute(
        "INSERT INTO tire_set (compound_id, label) VALUES (%s, %s) RETURNING *",
        (body.compound_id, body.label),
    ).fetchone()
    for corner, serial in body.tires.items():
        conn.execute(
            "INSERT INTO tire (serial, tire_set_id, corner) VALUES (%s, %s, %s)",
            (serial, ts["tire_set_id"], corner),
        )
    return ts


@router.get("/setup-parameters")
def parameters(conn=Depends(get_conn)):
    return conn.execute("SELECT * FROM setup_parameter ORDER BY category, code").fetchall()


@router.get("/stations")
def stations(conn=Depends(get_conn)):
    return conn.execute(
        """SELECT s.*, coalesce(json_agg(r.name ORDER BY r.name)
                         FILTER (WHERE r.role_id IS NOT NULL), '[]') AS roles
           FROM station s LEFT JOIN station_role r USING (station_id)
           GROUP BY s.station_id ORDER BY s.name"""
    ).fetchall()
