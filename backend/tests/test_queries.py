"""Historical, cross-test queries through the API."""


def run_ids(response):
    assert response.status_code == 200, response.text
    return {r["run_id"] for r in response.json()}


def test_example_query_from_the_brief(client):
    """'All runs of the current season by driver X, on compound Y, asphalt 30-40 C.'"""
    r = client.get("/api/runs", params={"season_id": 2, "driver_id": 1, "compound_id": 1,
                                        "asphalt_min_c": 30, "asphalt_max_c": 40})
    assert run_ids(r) == {1, 3, 4}


def test_temperature_range_is_inclusive_and_excludes_outside_runs(client):
    assert run_ids(client.get("/api/runs", params={"asphalt_min_c": 35, "asphalt_max_c": 38})) == {1, 3}


def test_filter_by_setup_parameter_value(client):
    r = client.get("/api/runs", params={"param": "spring_rate", "param_corner": "FL", "param_min": 50})
    assert run_ids(r) == {2, 3}


def test_filter_by_activity_and_vehicle(client):
    assert run_ids(client.get("/api/runs", params={"activity": "skidpad"})) == {3}
    assert run_ids(client.get("/api/runs", params={"vehicle_id": 2})) == {4}


def test_filter_by_objective(client):
    assert run_ids(client.get("/api/runs", params={"objective_id": 1})) == {1, 3}


def test_sort_by_best_lap(client):
    rows = client.get("/api/runs", params={"layout_id": 1, "sort": "best_lap_ms", "desc": False}).json()
    assert [r["run_id"] for r in rows] == [2, 1, 5, 4]


def test_unknown_sort_column_is_refused(client):
    r = client.get("/api/runs", params={"sort": "run_id; DROP TABLE run"})
    assert r.status_code == 422


def test_plan_versus_actual(client):
    outcome = {(p["planned_run_id"], p["run_id"]): p["outcome"]
               for p in client.get("/api/tests/1").json()["plan_vs_actual"]}
    assert outcome == {(1, 1): "as_planned", (2, 2): "modified",
                       (3, None): "cancelled", (None, 3): "unplanned"}


def test_setup_story_explains_what_changed_and_why(client):
    story = {r["run_id"]: r["changes"] for r in client.get("/api/vehicles/1/setup-story").json()}
    assert story[1] == [] and story[3] == []
    changes = {(c["parameter"], c["corner"]): (c["old_value"], c["new_value"], c["reason"])
               for c in story[2]}
    assert changes == {("spring_rate", "FL"): (40, 50, "Understeer"),
                       ("spring_rate", "FR"): (40, 50, "Understeer")}


def test_derived_setup_copies_parent_and_overrides(client):
    r = client.post("/api/setups", json={"vehicle_id": 1, "parent_id": 2, "reason": "More rotation",
                                         "values": [{"parameter": "power_limit", "value": 70}]})
    assert r.status_code == 201, r.text
    values = {(v["code"], v["corner"]): v["value"] for v in r.json()["values"]}
    assert values[("power_limit", None)] == 70 and values[("spring_rate", "FL")] == 50
    diff = client.get(f"/api/setups/2/diff/{r.json()['snapshot_id']}").json()
    assert [(d["code"], d["value_a"], d["value_b"]) for d in diff] == [("power_limit", 80, 70)]


def test_setup_value_outside_parameter_range_is_refused(client):
    r = client.post("/api/setups", json={"vehicle_id": 1, "parent_id": 2, "reason": "x",
                                         "values": [{"parameter": "spring_rate", "corner": "FL",
                                                     "value": 500}]})
    assert r.status_code == 422


def test_api_maps_constraint_violations_to_clear_errors(client):
    r = client.post("/api/tests/2/runs", json={"seq": 5, "layout_id": 1, "driver_id": 1,
                                               "setup_id": 1, "started_at": "2026-10-15T12:00:00+01:00"})
    assert r.status_code == 422
    assert r.json()["detail"]["constraint"] == "run_setup_id_vehicle_id_fkey"


def test_full_run_lifecycle_through_the_api(client):
    run = client.post("/api/tests/2/runs", json={
        "seq": 2, "layout_id": 2, "driver_id": 2, "setup_id": 3, "tire_set_id": 1,
        "started_at": "2026-10-15T15:00:00+01:00", "ambient_temp_c": 26, "asphalt_temp_c": 39})
    assert run.status_code == 201, run.text
    rid = run.json()["run_id"]
    laps = client.post(f"/api/runs/{rid}/laps", json=[
        {"lap_number": 1, "lap_time_ms": 5300}, {"lap_number": 2, "lap_time_ms": 5150}])
    assert laps.json() == {"laps_completed": 2, "distance_m": 114.6, "best_lap_ms": 5150}
    m = client.post(f"/api/runs/{rid}/measurements", json={
        "phase": "post", "measured_at": "2026-10-15T15:10:00+01:00",
        "tires": [{"corner": c, "pressure_kpa": 95, "temp_outer_c": 50, "temp_center_c": 55,
                   "temp_inner_c": 60} for c in ("FL", "FR", "RL", "RR")]})
    assert m.status_code == 201
    detail = client.get(f"/api/runs/{rid}").json()
    assert len(detail["measurements"][0]["tires"]) == 4
