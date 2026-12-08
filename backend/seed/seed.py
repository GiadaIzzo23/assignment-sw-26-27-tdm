"""Realistic seed data: two seasons, two car generations, a full testing history.

Deterministic (fixed random seed) so that tests and screenshots are reproducible.
Run with:  python -m seed.seed      (skips if the database already has data)
"""
import hashlib
import random
from datetime import date, datetime, time, timedelta, timezone

import psycopg
from pathlib import Path

from app.config import settings

rng = random.Random(42)
TZ = timezone(timedelta(hours=1))
CORNERS = ("FL", "FR", "RL", "RR")

# code, label, category, scope, unit, min, max
PARAMETERS = [
    ("spring_rate", "Spring rate", "suspension", "corner", "N/mm", 10, 120),
    ("damper_bump", "Damper bump", "suspension", "corner", "clicks", 0, 24),
    ("damper_rebound", "Damper rebound", "suspension", "corner", "clicks", 0, 24),
    ("arb_front", "Front anti-roll bar", "suspension", "vehicle", "N/mm", 0, 200),
    ("arb_rear", "Rear anti-roll bar", "suspension", "vehicle", "N/mm", 0, 200),
    ("static_camber", "Static camber", "alignment", "corner", "deg", -5, 2),
    ("static_toe", "Static toe", "alignment", "corner", "deg", -2, 2),
    ("camber_shim", "Camber shims", "alignment", "corner", "mm", 0, 12),
    ("corner_weight", "Corner weight", "weight", "corner", "kg", 30, 120),
    ("ride_height_front", "Front ride height", "suspension", "vehicle", "mm", 15, 60),
    ("ride_height_rear", "Rear ride height", "suspension", "vehicle", "mm", 15, 60),
    ("power_limit", "Power limit", "control", "vehicle", "kW", 0, 80),
    ("torque_vectoring_gain", "Torque vectoring gain", "control", "vehicle", "ratio", 0, 1),
    ("max_motor_speed", "Max motor speed", "control", "vehicle", "rpm", 0, 20000),
    ("regen_torque_limit", "Regenerative torque limit", "control", "vehicle", "N*m", 0, 30),
]

LAYOUTS = {  # location -> [(name, activity, lap length m, typical lap ms)]
    "Karting Circuit North": [("Endurance loop", "endurance", 1050.0, 68_000),
                              ("Autocross short", "autocross", 820.0, 54_000)],
    "Airfield Test Area": [("Skidpad", "skidpad", 57.3, 5_200),
                           ("Acceleration 75 m", "acceleration", 75.0, 4_100),
                           ("Brake test strip", "brake_test", 120.0, 9_000)],
}

DRIVERS = [("Giorgio Neri", 72.0), ("Marco Bianchi", 68.0), ("Sara Conti", 57.5), ("Luca Ferri", 74.0),
           ("Elena Russo", 61.0), ("Davide Greco", 70.5)]
ENGINEERS = ["Anna Moretti", "Paolo Galli", "Chiara Costa", "Matteo Fontana"]

STATIONS = {"Telemetry desk": ["Data engineer", "Live telemetry"],
            "Pit wall": ["Run coordinator", "Radio"],
            "Garage": ["Mechanic", "Tyre technician"],
            "Safety": ["Marshal", "First aid"]}

CHANGES = [  # (parameter, corners, delta, reason)
    ("spring_rate", ("FL", "FR"), 5, "Mid-corner understeer, stiffer front springs"),
    ("arb_rear", None, 15, "Slow rotation in hairpins, stiffer rear bar"),
    ("static_camber", ("FL", "FR"), -0.3, "Outer shoulder overheating on front tyres"),
    ("damper_rebound", ("RL", "RR"), 2, "Rear unsettled on kerbs"),
    ("torque_vectoring_gain", None, 0.1, "Driver asked for more yaw on exit"),
    ("power_limit", None, -10, "Energy budget for endurance simulation"),
    ("static_toe", ("RL", "RR"), 0.05, "Rear instability under braking"),
]

OBJECTIVES = [("Validate endurance energy budget", 1, 4), ("Tune torque vectoring", 1, 3),
              ("Tyre temperature window", 2, 3), ("Skidpad balance", 2, 2),
              ("Driver training", 3, 6), ("Brake balance validation", 3, 2)]


def baseline(vehicle_index: int) -> list[tuple[str, str | None, float]]:
    weight = 65 + vehicle_index * 2
    v = [("arb_front", None, 80), ("arb_rear", None, 60), ("ride_height_front", None, 30),
         ("ride_height_rear", None, 35), ("power_limit", None, 80),
         ("torque_vectoring_gain", None, 0.4), ("max_motor_speed", None, 18000),
         ("regen_torque_limit", None, 20)]
    for c in CORNERS:
        front = c[0] == "F"
        v += [("spring_rate", c, 45 if front else 50), ("damper_bump", c, 10),
              ("damper_rebound", c, 12), ("static_camber", c, -2.0 if front else -1.5),
              ("static_toe", c, -0.10 if front else 0.15), ("camber_shim", c, 4),
              ("corner_weight", c, weight if front else weight + 4)]
    return v


def main() -> None:
    with psycopg.connect(settings.database_url, options="-c search_path=tdm") as conn:
        if conn.execute("SELECT count(*) FROM season").fetchone()[0]:
            print("seed: database already populated, skipping")
        else:
            seed(conn)
            print("seed: done")
    from importer.import_sheet import import_file
    sample = Path(__file__).resolve().parent.parent / "importer" / "samples" / "legacy_2024_25.xlsx"
    with psycopg.connect(settings.database_url, options="-c search_path=tdm") as conn:
        if not conn.execute("SELECT 1 FROM staging.import_batch").fetchone():
            r = import_file(conn, sample)
            print(f"seed: imported {sample.name}: {r['loaded']} runs loaded, "
                  f"{r['duplicate']} duplicates and {r['rejected']} rejected rows reported")


def one(conn, query, args=()):
    return conn.execute(query, args).fetchone()[0]


def seed(conn: psycopg.Connection) -> None:
    # Previous season: only exists in the legacy spreadsheet (see importer/samples).
    legacy = one(conn, "INSERT INTO season (name, start_date, end_date) "
                       "VALUES ('2024/25', '2024-09-01', '2025-08-31') RETURNING season_id")
    one(conn, "INSERT INTO vehicle (code, name, powertrain, first_season_id) "
              "VALUES ('EV-24', 'Electric gen. 4', 'electric', %s) RETURNING vehicle_id", (legacy,))
    seasons = [one(conn, "INSERT INTO season (name, start_date, end_date) VALUES (%s,%s,%s) "
                         "RETURNING season_id", (n, s, e))
               for n, s, e in [("2025/26", date(2025, 9, 1), date(2026, 8, 31)),
                               ("2026/27", date(2026, 9, 1), date(2027, 8, 31))]]
    vehicles = [one(conn, "INSERT INTO vehicle (code, name, powertrain, first_season_id) "
                          "VALUES (%s,%s,'electric',%s) RETURNING vehicle_id", (c, n, s))
                for c, n, s in [("EV-25", "Electric gen. 5", seasons[0]),
                                ("EV-26", "Electric gen. 6", seasons[1])]]
    drivers = []
    for name, weight in DRIVERS:
        pid = one(conn, "INSERT INTO person (full_name) VALUES (%s) RETURNING person_id", (name,))
        conn.execute("INSERT INTO driver VALUES (%s, %s)", (pid, weight))
        drivers.append(pid)
    veteran, drivers = drivers[0], drivers[1:]  # Giorgio raced only in 2024/25
    for alias, pid in [("giorgio", veteran), ("g. neri", veteran), ("neri g.", veteran),
                       ("marco", drivers[0]), ("sara", drivers[1]), ("luca f.", drivers[2])]:
        conn.execute("INSERT INTO alias VALUES ('driver', %s, %s)", (alias, pid))
    for alias in ("ev24", "gen 4", "gen4"):
        conn.execute("INSERT INTO alias SELECT 'vehicle', %s, vehicle_id FROM vehicle "
                     "WHERE code = 'EV-24'", (alias,))
    engineers = [one(conn, "INSERT INTO person (full_name) VALUES (%s) RETURNING person_id", (n,))
                 for n in ENGINEERS]

    layouts = {}  # location_id -> [(layout_id, activity, length, lap_ms)]
    for loc, lays in LAYOUTS.items():
        lid = one(conn, "INSERT INTO track_location (name, country) VALUES (%s, 'Italy') "
                        "RETURNING location_id", (loc,))
        layouts[lid] = [(one(conn, """INSERT INTO track_layout (location_id, name, activity,
                                        lap_length_m, length_verified)
                                      VALUES (%s,%s,%s,%s,true) RETURNING layout_id""",
                             (lid, n, a, length)), a, length, ms) for n, a, length, ms in lays]

    for alias, layout in [("endu", "Endurance loop"), ("acc", "Acceleration 75 m"),
                          ("accel", "Acceleration 75 m"), ("ax", "Autocross short")]:
        conn.execute("INSERT INTO alias SELECT 'layout', %s, layout_id FROM track_layout "
                     "WHERE name = %s", (alias, layout))

    params = {code: (one(conn, """INSERT INTO setup_parameter (code, label, category, scope, unit,
                                     min_value, max_value) VALUES (%s,%s,%s,%s,%s,%s,%s)
                                  RETURNING parameter_id""", p), p[3])
              for p in PARAMETERS for code in [p[0]]}

    compounds = [one(conn, "INSERT INTO tire_compound (manufacturer, name, condition) "
                           "VALUES (%s,%s,%s) RETURNING compound_id", c)
                 for c in [("Hoosier", "R25B", "dry"), ("Hoosier", "LCO", "dry"),
                           ("Hoosier", "Wet W10", "wet")]]
    tire_sets = []
    for i in range(1, 10):
        comp = compounds[0] if i <= 5 else compounds[1] if i <= 8 else compounds[2]
        ts = one(conn, "INSERT INTO tire_set (compound_id, label, acquired_on) VALUES (%s,%s,%s) "
                       "RETURNING tire_set_id", (comp, f"S-{i:02d}", date(2024, 9, 1)))
        for c in CORNERS:
            conn.execute("INSERT INTO tire VALUES (%s,%s,%s)", (f"HZ{i:02d}{c}{1000 + i * 7}", ts, c))
        tire_sets.append((ts, comp))
    dry_sets = [t for t, c in tire_sets if c != compounds[2]]

    for station, roles in STATIONS.items():
        sid = one(conn, "INSERT INTO station (name) VALUES (%s) RETURNING station_id", (station,))
        for r in roles:
            conn.execute("INSERT INTO station_role (station_id, name) VALUES (%s,%s)", (sid, r))
    roles = [r[0] for r in conn.execute("SELECT role_id FROM station_role ORDER BY role_id")]

    objectives = {s: [one(conn, """INSERT INTO test_objective (season_id, title, priority,
                                    desired_repetitions) VALUES (%s,%s,%s,%s)
                                 RETURNING objective_id""", (s, t, p, r))
                      for t, p, r in OBJECTIVES] for s in seasons}

    # Each vehicle gets a baseline setup; every season tests with its own car.
    current_setup = {}
    for i, v in enumerate(vehicles):
        sid = one(conn, "INSERT INTO setup_snapshot (vehicle_id, name, created_at) "
                        "VALUES (%s, %s, %s) RETURNING snapshot_id",
                  (v, "Baseline", datetime(2025 + i, 9, 15, tzinfo=TZ)))
        for code, corner, value in baseline(i):
            pid, scope = params[code]
            conn.execute("INSERT INTO setup_value VALUES (%s,%s,%s,%s,%s)",
                         (sid, pid, scope, corner, value))
        current_setup[v] = sid

    def derive(vehicle: int, when: datetime) -> int:
        code, corners, delta, reason = rng.choice(CHANGES)
        parent = current_setup[vehicle]
        sid = one(conn, """INSERT INTO setup_snapshot (vehicle_id, parent_id, reason, created_at,
                              created_by) VALUES (%s,%s,%s,%s,%s) RETURNING snapshot_id""",
                  (vehicle, parent, reason, when, rng.choice(engineers)))
        conn.execute("""INSERT INTO setup_value SELECT %s, parameter_id, scope, corner, value
                        FROM setup_value WHERE snapshot_id = %s""", (sid, parent))
        lo, hi = next((p[5], p[6]) for p in PARAMETERS if p[0] == code)
        conn.execute("""UPDATE setup_value SET value = least(greatest(value + %s, %s), %s)
                        WHERE snapshot_id = %s AND parameter_id = %s
                          AND (%s::corner_t[] IS NULL OR corner = ANY(%s::corner_t[]))""",
                     (delta, lo, hi, sid, params[code][0], list(corners) if corners else None,
                      list(corners) if corners else None))
        current_setup[vehicle] = sid
        return sid

    tire_usage = {t: 0 for t in dry_sets}
    for s_idx, (season, vehicle) in enumerate(zip(seasons, vehicles)):
        day = date(2025 + s_idx, 9, 6)
        n_tests = 8 if s_idx == 1 else 7
        for t_idx in range(n_tests):
            loc = list(layouts)[t_idx % 2]
            day += timedelta(days=rng.choice([7, 14, 21]))
            if s_idx == 1 and t_idx == n_tests - 1:  # an upcoming test, planned but not driven
                day = max(day, date.today() + timedelta(days=10))
            # tests after today are only planned; the most recent one is still being analysed
            status = "planned" if day > date.today() else "completed"
            last = day > date.today() - timedelta(days=10)
            ambient = rng.uniform(8, 28) if day.month in (10, 11, 3, 4) else rng.uniform(2, 14)
            test = one(conn, """INSERT INTO test (season_id, vehicle_id, location_id, test_date,
                                   status, problems, conclusions) VALUES (%s,%s,%s,%s,%s,%s,%s)
                                RETURNING test_id""",
                       (season, vehicle, loc, day, status,
                        rng.choice([None, "Inverter overtemperature after run 3",
                                    "CAN logger lost sync for 2 minutes",
                                    "Rain in the afternoon, wet runs only"]),
                        None if last or status == "planned" else
                        rng.choice(["Stiffer front springs reduced understeer, keep for next test",
                                    "Energy target met with 12% margin",
                                    "Tyres reached window after 3 laps, consider pre-heating"])))
            objs = rng.sample(objectives[season], 2)
            for o in objs:
                conn.execute("INSERT INTO test_objective_link VALUES (%s,%s)", (test, o))
            for role in rng.sample(roles, 5):
                conn.execute("INSERT INTO station_assignment VALUES (%s,%s,%s,%s)",
                             (test, role, rng.choice(engineers), rng.choice(["Paddock A", "Pit lane", None])))

            n_planned = rng.randint(4, 6)
            planned = []
            for seq in range(1, n_planned + 1):
                layout, activity, length, lap_ms = rng.choice(layouts[loc])
                laps = {"endurance": 12, "autocross": 5, "skidpad": 4,
                        "acceleration": 1, "brake_test": 3}[activity]
                pid = one(conn, """INSERT INTO planned_run (test_id, seq, layout_id, driver_id,
                                      planned_start, target_lap_time_ms, expected_laps,
                                      energy_limit_kwh, setup_id)
                                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING planned_run_id""",
                          (test, seq, layout, rng.choice(drivers), time(9 + seq, 0),
                           int(lap_ms * 0.97), laps,
                           round(rng.uniform(3, 7), 1) if activity == "endurance" else None,
                           current_setup[vehicle]))
                planned.append((pid, seq, layout, activity, length, lap_ms, laps))
            if status == "planned":
                continue

            start = datetime.combine(day, time(9, 30), TZ)
            seq = 0
            for pid, pseq, layout, activity, length, lap_ms, laps in planned:
                if rng.random() < 0.12:  # cancelled on the day
                    conn.execute("UPDATE planned_run SET status = 'cancelled' "
                                 "WHERE planned_run_id = %s", (pid,))
                    continue
                seq += 1
                start += timedelta(minutes=rng.randint(35, 70))
                setup = derive(vehicle, start - timedelta(minutes=10)) \
                    if seq > 1 and rng.random() < 0.3 else current_setup[vehicle]
                planned_driver = one(conn, "SELECT driver_id FROM planned_run "
                                           "WHERE planned_run_id = %s", (pid,))
                driver = rng.choice(drivers) if rng.random() < 0.15 else planned_driver
                make_run(conn, test, vehicle, pid, seq, layout, activity, length, lap_ms,
                         laps, driver, setup, rng.choice(dry_sets), start, ambient, objs,
                         tire_usage, engineers)
            if rng.random() < 0.6:  # an extra run nobody planned
                seq += 1
                start += timedelta(minutes=45)
                layout, activity, length, lap_ms = rng.choice(layouts[loc])
                make_run(conn, test, vehicle, None, seq, layout, activity, length, lap_ms,
                         3, rng.choice(drivers), current_setup[vehicle], rng.choice(dry_sets),
                         start, ambient, [], tire_usage, engineers)


def make_run(conn, test, vehicle, planned_id, seq, layout, activity, length, lap_ms, laps,
             driver, setup, tire_set, start, ambient, objectives, tire_usage, engineers):
    ambient = round(ambient + rng.uniform(-1.5, 3), 1)
    asphalt = round(ambient + rng.uniform(6, 18), 1)
    aborted = rng.random() < 0.08
    done = rng.randint(1, max(1, laps - 1)) if aborted else laps
    run = one(conn, """INSERT INTO run (test_id, vehicle_id, planned_run_id, seq, layout_id,
                          driver_id, setup_id, tire_set_id, started_at, ended_at, ambient_temp_c,
                          asphalt_temp_c, expected_laps, status, notes)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING run_id""",
              (test, vehicle, planned_id, seq, layout, driver, setup, tire_set, start,
               start + timedelta(milliseconds=lap_ms * (done + 1)), ambient, asphalt,
               laps, "aborted" if aborted else "completed",
               "Stopped by the driver: vibration" if aborted else None))
    for o in objectives:
        if rng.random() < 0.6:
            conn.execute("INSERT INTO run_objective VALUES (%s,%s)", (run, o))
    # Temperature window: best grip between 30 and 40 C of asphalt.
    grip = 1 + abs(asphalt - 35) * 0.002
    for n in range(1, done + 1):
        warm = 1.04 if n == 1 and activity in ("endurance", "autocross") else 1.0
        t = int(lap_ms * grip * warm * rng.uniform(0.975, 1.03))
        cones = rng.random() < 0.07
        conn.execute("INSERT INTO lap VALUES (%s,%s,%s,%s,%s)",
                     (run, n, t, 2000 if cones else 0, not (n == 1 and warm > 1)))
    tire_usage[tire_set] += done
    for phase, offset, heat in (("pre", -15, 0), ("post", 5 + done, 1)):
        sid = one(conn, """INSERT INTO measurement_session (run_id, phase, measured_at, measured_by)
                           VALUES (%s,%s,%s,%s) RETURNING session_id""",
                  (run, phase, start + timedelta(minutes=offset), rng.choice(engineers)))
        for c in ("FL", "FR", "RL", "RR"):
            base = ambient + heat * (asphalt * 0.9 + rng.uniform(5, 20))
            conn.execute("INSERT INTO tire_measurement VALUES (%s,%s,%s,%s,%s,%s)",
                         (sid, c, round(82 + heat * rng.uniform(8, 16), 1),
                          round(base + rng.uniform(-2, 4), 1), round(base + rng.uniform(0, 5), 1),
                          round(base + rng.uniform(2, 8), 1)))
            conn.execute("INSERT INTO alignment_measurement VALUES (%s,%s,%s,%s)",
                         (sid, c, round((-2.0 if c[0] == "F" else -1.5) + rng.uniform(-0.15, 0.15), 2),
                          round((-0.1 if c[0] == "F" else 0.15) + rng.uniform(-0.05, 0.05), 2)))
    name = f"run{run:04d}_{activity}.mf4"
    conn.execute("""INSERT INTO data_file (test_id, run_id, kind, file_name, storage_uri,
                       size_bytes, sha256, recorded_at, metadata)
                    VALUES (%s,%s,'telemetry',%s,%s,%s,%s,%s,%s)""",
                 (test, run, name, f"s3://tdm-logs/{start:%Y/%m/%d}/{name}",
                  rng.randint(20, 400) * 1_000_000, hashlib.sha256(name.encode()).hexdigest(),
                  start, psycopg.types.json.Jsonb({"logger": "Vector GL2000", "sample_rate_hz": 100,
                                                   "channels": rng.randint(180, 260)})))


if __name__ == "__main__":
    main()
