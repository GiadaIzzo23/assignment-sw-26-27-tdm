"""Mileage and best laps are derived, never stored, and always in sync with laps."""
from decimal import Decimal


def distance(db, run_id):
    return db.execute("SELECT distance_m FROM run_distance WHERE run_id = %s", (run_id,)).fetchone()[0]


def test_run_distance_counts_every_lap_driven(db):
    # 3 laps x 1000 m, the invalid out-lap included: the car still covered it
    assert distance(db, 1) == Decimal("3000")
    assert distance(db, 3) == Decimal("114.6")  # 2 x 57.3 m skidpad


def test_run_without_laps_has_zero_distance(db):
    db.execute("""INSERT INTO run (run_id, test_id, vehicle_id, seq, layout_id, driver_id, setup_id,
                  started_at) OVERRIDING SYSTEM VALUE VALUES (99, 1, 1, 99, 1, 1, 2, now())""")
    assert distance(db, 99) == 0


def test_mileage_follows_new_laps_without_manual_sync(db):
    before = distance(db, 2)
    db.execute("INSERT INTO lap VALUES (2, 3, 64200, 0, true)")
    assert distance(db, 2) == before + 1000


def test_best_lap_ignores_invalid_laps_and_includes_penalties(db):
    # run 1: out-lap 75.0 s (invalid), 66.0 s, 65.0 s + 2 s penalty = 67.0 s
    row = db.execute("SELECT lap_number, total_time_ms FROM best_lap WHERE run_id = 1").fetchone()
    assert row == (2, 66000)


def test_vehicle_lifetime_mileage(client):
    rows = {r["name"]: r for r in client.get("/api/mileage/vehicles").json()}
    assert rows["CAR-A"]["distance_km"] == 6.115   # 3000 + 2000 + 114.6 + 1000 m
    assert rows["CAR-B"]["distance_km"] == 2.0


def test_driver_mileage_per_season(client):
    rows = client.get("/api/mileage/drivers", params={"per": "season"}).json()
    got = {(r["name"], r["season_id"]): r["distance_km"] for r in rows}
    assert got == {("Driver X", 1): 1.0, ("Driver X", 2): 5.115, ("Driver Y", 2): 2.0}


def test_mileage_per_test(client):
    rows = client.get("/api/mileage/vehicles", params={"per": "test"}).json()
    got = {(r["name"], r["test_id"]): r["distance_km"] for r in rows}
    assert got[("CAR-A", 1)] == 5.115 and got[("CAR-A", 3)] == 1.0


def test_test_detail_reports_total_distance(client):
    assert client.get("/api/tests/1").json()["distance_km"] == 5.1146
