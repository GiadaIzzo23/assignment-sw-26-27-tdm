"""Vehicle and driver mileage, always derived from laps x verified layout length."""
from typing import Literal

from fastapi import APIRouter, Depends

from ..db import get_conn

router = APIRouter(prefix="/mileage", tags=["mileage"])

GROUPINGS = {
    "run": "run_id",
    "test": "test_id",
    "season": "season_id",
    "lifetime": None,
}


@router.get("/{subject}")
def mileage(subject: Literal["vehicles", "drivers"],
            per: Literal["run", "test", "season", "lifetime"] = "lifetime",
            conn=Depends(get_conn)):
    """Cumulative distance per vehicle or driver, grouped per run, test, season
    or over the whole lifespan. Nothing is stored: it is computed from laps."""
    key, name = ("vehicle_id", "v.code") if subject == "vehicles" else ("driver_id", "p.full_name")
    group = GROUPINGS[per]
    extra = f", rd.{group}" if group else ""
    join = ("JOIN vehicle v ON v.vehicle_id = rd.vehicle_id" if subject == "vehicles"
            else "JOIN person p ON p.person_id = rd.driver_id")
    return conn.execute(  # identifiers come from the fixed maps above, never from input
        f"""SELECT rd.{key}, {name} AS name{extra},
                   sum(rd.laps_completed) AS laps,
                   round(sum(rd.distance_m) / 1000.0, 3) AS distance_km
            FROM run_distance rd {join}
            GROUP BY rd.{key}, {name}{extra}
            ORDER BY {name}{extra}"""
    ).fetchall()
