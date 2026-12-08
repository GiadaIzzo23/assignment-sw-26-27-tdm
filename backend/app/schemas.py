"""Request bodies. Units follow the column suffixes documented in the schema."""
from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

Corner = Literal["FL", "FR", "RL", "RR"]


class TestIn(BaseModel):
    season_id: int
    vehicle_id: int
    location_id: int
    test_date: date
    status: Literal["planned", "in_progress", "completed", "cancelled"] = "planned"
    problems: str | None = None
    conclusions: str | None = None
    objective_ids: list[int] = []


class TestPatch(BaseModel):
    status: Literal["planned", "in_progress", "completed", "cancelled"] | None = None
    problems: str | None = None
    conclusions: str | None = None


class PlannedRunIn(BaseModel):
    seq: int
    layout_id: int
    driver_id: int | None = None
    planned_start: time | None = None
    target_lap_time_ms: int | None = None
    expected_laps: int
    energy_limit_kwh: Decimal | None = None
    setup_id: int | None = None
    notes: str | None = None


class RunIn(BaseModel):
    seq: int
    planned_run_id: int | None = Field(None, description="NULL marks an unplanned run")
    layout_id: int
    driver_id: int
    setup_id: int
    tire_set_id: int | None = None
    started_at: datetime
    ended_at: datetime | None = None
    ambient_temp_c: Decimal | None = None
    asphalt_temp_c: Decimal | None = None
    expected_laps: int | None = None
    status: Literal["completed", "aborted"] = "completed"
    notes: str | None = None
    objective_ids: list[int] = []


class LapIn(BaseModel):
    lap_number: int
    lap_time_ms: int
    penalty_ms: int = 0
    is_valid: bool = True


class TireReading(BaseModel):
    corner: Corner
    pressure_kpa: Decimal | None = None
    temp_outer_c: Decimal | None = None
    temp_center_c: Decimal | None = None
    temp_inner_c: Decimal | None = None


class AlignmentReading(BaseModel):
    corner: Corner
    camber_deg: Decimal | None = None
    toe_deg: Decimal | None = None


class MeasurementIn(BaseModel):
    phase: Literal["pre", "post"]
    measured_at: datetime
    measured_by: int | None = None
    tires: list[TireReading] = []
    alignment: list[AlignmentReading] = []


class SetupValueIn(BaseModel):
    parameter: str = Field(description="setup_parameter.code, e.g. spring_rate")
    corner: Corner | None = None
    value: Decimal


class SetupIn(BaseModel):
    """A new snapshot. With parent_id, only the changed values are sent and
    the rest is copied from the parent (copy-on-write)."""
    vehicle_id: int
    parent_id: int | None = None
    name: str | None = None
    reason: str | None = None
    values: list[SetupValueIn]


class DataFileIn(BaseModel):
    run_id: int | None = None
    kind: Literal["telemetry", "can_log", "video", "setup_sheet", "report", "other"]
    file_name: str
    storage_uri: str
    size_bytes: int | None = None
    sha256: str | None = Field(None, pattern="^[0-9a-f]{64}$")
    recorded_at: datetime | None = None
    metadata: dict = {}
