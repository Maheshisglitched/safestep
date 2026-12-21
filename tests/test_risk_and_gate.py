"""Focused pytest tests for SafeStep risk rules and human approval gate."""

from __future__ import annotations

import pytest
from backend.pipeline.planner import select_actions, validate_action_ids
from backend.pipeline.risk import evaluate_risk
from fastapi.testclient import TestClient


def test_flash_flood_severe_rule() -> None:
    risk = evaluate_risk(
        {
            "temperature_c": 27.0,
            "apparent_temperature_c": 30.0,
            "rain_mm_next_6h": 72.0,
            "rain_mm_24h": 118.0,
            "wind_gust_kmh": 54.0,
            "pm2_5_ugm3": 30.0,
            "rainfall_past_90d_mm": 400.0,
        }
    )
    assert risk["risk_level"] == "Severe"
    assert risk["primary_hazard"] == "flash_flood"
    assert any("rainfall" in r.lower() for r in risk["reasons"])


def test_smog_uses_pm25_ugm3() -> None:
    high = evaluate_risk({"pm2_5_ugm3": 140.0, "rainfall_past_90d_mm": 200.0})
    assert high["primary_hazard"] == "smog"
    assert high["risk_level"] == "High"
    assert any("PM2.5" in r and "µg/m³" in r for r in high["reasons"])

    severe = evaluate_risk({"pm2_5_ugm3": 265.0, "rainfall_past_90d_mm": 200.0})
    assert severe["risk_level"] == "Severe"


def test_water_scarcity_uses_jjas_monsoon_and_reports() -> None:
    risk = evaluate_risk(
        {
            "monsoon_current_mm": 210.0,
            "monsoon_10yr_avg_mm": 480.0,
            "monsoon_deficit_pct": 56.3,
            "monsoon_year": 2026,
        },
        water_reports_count=2,
    )
    assert risk["primary_hazard"] == "water_scarcity"
    assert risk["risk_level"] == "Severe"
    assert risk["is_demo_indicator"] is True
    assert any("June–September" in r and "10-year" in r and "2" in r for r in risk["reasons"])


def test_planner_returns_valid_playbook_actions_only() -> None:
    chosen = select_actions("flash_flood")
    assert len(chosen) == 3
    assert validate_action_ids(chosen) == chosen
    with pytest.raises(ValueError):
        validate_action_ids(["invented_action", chosen[0], chosen[1]])


def test_simulated_flash_flood_approval_gate_and_edit(client: TestClient) -> None:
    # 1. Trigger simulated flash flood for Dhule -> Severe -> pending_approval
    res = client.post(
        "/api/pipeline/run",
        json={"location": "dhule", "simulate_scenario": "flash_flood"},
    )
    assert res.status_code == 200
    plan = res.json()
    assert plan["status"] == "pending_approval"
    assert plan["risk_level"] == "Severe"
    assert plan["is_simulated"] is True

    # 2. Citizen STILL sees risk, reasons, and 3 playbook actions labelled unverified
    citizen = client.get("/api/citizen/plan?location=dhule&mode=simulated&lang=en").json()
    assert citizen["verified"] is False
    assert citizen["verification_label"] == "Not yet verified by coordinator"
    assert citizen["is_simulated"] is True
    assert len(citizen["actions"]) == 3

    # 3. Coordinator filters by location and sees the pending plan
    overview = client.get("/api/coordinator/overview?location=dhule").json()
    assert len(overview["pending_plans"]) == 1
    assert overview["pending_plans"][0]["location_name"] == "Dhule"

    # 4. Rejecting non-playbook action on Edit fails validation
    bad_edit = client.post(
        f"/api/coordinator/plans/{plan['id']}/decision",
        json={
            "decision": "edit",
            "action_ids": ["fake_id", "ff_higher_ground", "ff_avoid_water"],
            "note": "bad test",
        },
    )
    assert bad_edit.status_code == 400

    # 5. Valid Edit swaps playbook actions + adds note and publishes within SafeStep
    ok_edit = client.post(
        f"/api/coordinator/plans/{plan['id']}/decision",
        json={
            "decision": "edit",
            "action_ids": ["ff_higher_ground", "ff_avoid_water", "ff_check_neighbors"],
            "note": "Prioritized elderly check-ins.",
        },
    )
    assert ok_edit.status_code == 200
    published = ok_edit.json()
    assert published["status"] == "published"
    assert published["action_ids"] == [
        "ff_higher_ground",
        "ff_avoid_water",
        "ff_check_neighbors",
    ]

    # 6. Citizen now sees the approved SafeStep plan
    citizen_after = client.get("/api/citizen/plan?location=dhule&mode=simulated&lang=en").json()
    assert citizen_after["verified"] is True
    assert citizen_after["verification_label"] == "Coordinator approved"
    assert citizen_after["reviewer_note"] == "Prioritized elderly check-ins."


def test_one_tap_help_request_gps_and_priority_order(client: TestClient) -> None:
    # 1. Submit non-urgent water request first (no required fields besides location + need_type)
    r_water = client.post(
        "/api/help-requests",
        json={"location": "mumbai", "need_type": "water", "client_request_id": "req_water_1"},
    )
    assert r_water.status_code == 201
    assert r_water.json()["latitude"] is None

    # 2. Submit urgent medical request second
    r_med = client.post(
        "/api/help-requests",
        json={"location": "mumbai", "need_type": "medical", "client_request_id": "req_med_1"},
    )
    assert r_med.status_code == 201
    med_id = r_med.json()["id"]

    # 3. Attach GPS and optional details asynchronously
    patched = client.patch(
        f"/api/help-requests/{med_id}/details",
        json={
            "client_request_id": "req_med_1",
            "latitude": 19.076,
            "longitude": 72.8777,
            "reporter_name": "Asha",
            "landmark": "Station Rd",
        },
    )
    assert patched.status_code == 200
    assert patched.json()["latitude"] == 19.076
    assert patched.json()["reporter_name"] == "Asha"

    # 4. Duplicate client_request_id returns existing record (safe retry)
    dup = client.post(
        "/api/help-requests",
        json={"location": "mumbai", "need_type": "medical", "client_request_id": "req_med_1"},
    )
    assert dup.status_code == 201
    assert dup.json()["id"] == med_id

    # 5. Submit "other" AFTER medical — coordinator must still list Medical at top
    client.post("/api/help-requests", json={"location": "mumbai", "need_type": "other"})
    overview = client.get("/api/coordinator/overview?location=mumbai").json()
    assert overview["help_requests"][0]["need_type"] == "medical"
    assert overview["help_requests"][0]["id"] == med_id
