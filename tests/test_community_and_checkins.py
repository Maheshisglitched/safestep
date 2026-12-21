"""Focused pytest tests for Community Reports and Safe Check-In."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_community_reports_verify_dismiss_and_rate_limit(client: TestClient) -> None:
    # 1. Submit report -> starts as unverified, NOT shown on citizen page
    r1 = client.post(
        "/api/reports",
        json={
            "location": "mumbai",
            "report_type": "water_logging",
            "device_id": "dev_a",
            "client_report_id": "rep_1",
        },
    )
    assert r1.status_code == 201
    rep_id = r1.json()["id"]
    assert r1.json()["status"] == "unverified"
    assert client.get("/api/citizen/reports?location=mumbai").json()["reports"] == []

    # 2. Offline retry with same client_report_id is safely deduplicated
    r1_retry = client.post(
        "/api/reports",
        json={
            "location": "mumbai",
            "report_type": "water_logging",
            "device_id": "dev_a",
            "client_report_id": "rep_1",
        },
    )
    assert r1_retry.status_code == 201
    assert r1_retry.json()["id"] == rep_id

    # 3. Repeat submission from same device/location/type within 10m returns 429
    r_dup = client.post(
        "/api/reports",
        json={
            "location": "mumbai",
            "report_type": "water_logging",
            "device_id": "dev_a",
            "client_report_id": "rep_2",
        },
    )
    assert r_dup.status_code == 429

    # 4. Second report from another device -> Dismissed -> never shown to citizens
    r_smoke = client.post(
        "/api/reports",
        json={"location": "mumbai", "report_type": "smoke", "device_id": "dev_b"},
    ).json()
    client.post(
        f"/api/coordinator/reports/{r_smoke['id']}/decision",
        json={"decision": "dismiss"},
    )

    # 5. Verify first report -> ONLY verified report appears on citizen page
    ver = client.post(
        f"/api/coordinator/reports/{rep_id}/decision",
        json={"decision": "verify"},
    )
    assert ver.status_code == 200
    assert ver.json()["status"] == "verified"

    citizen_reps = client.get("/api/citizen/reports?location=mumbai").json()["reports"]
    assert len(citizen_reps) == 1
    assert citizen_reps[0]["id"] == rep_id


def test_safe_checkin_one_response_per_device_per_plan(client: TestClient) -> None:
    plan = client.post(
        "/api/pipeline/run",
        json={"location": "dhule", "simulate_scenario": "flash_flood"},
    ).json()
    pid = plan["id"]

    # Device 1 marks safe
    c1 = client.post(
        "/api/checkins",
        json={"plan_id": pid, "location": "dhule", "device_id": "dev_1", "status": "safe"},
    )
    assert c1.status_code == 200

    # Device 1 changes mind to need_help -> updates row, total stays 1!
    c2 = client.post(
        "/api/checkins",
        json={"plan_id": pid, "location": "dhule", "device_id": "dev_1", "status": "need_help"},
    )
    assert c2.status_code == 200

    # Device 2 marks safe
    client.post(
        "/api/checkins",
        json={"plan_id": pid, "location": "dhule", "device_id": "dev_2", "status": "safe"},
    )

    ov = client.get("/api/coordinator/overview?location=dhule").json()
    assert ov["checkin_counts"] == {"safe": 1, "need_help": 1, "total": 2}


def test_only_recent_verified_water_reports_count_towards_current_risk(
    client: TestClient,
) -> None:
    from backend import db

    client.post("/api/help-requests", json={"location": "pune", "need_type": "water"})
    report = client.post(
        "/api/reports",
        json={"location": "pune", "report_type": "no_water", "device_id": "device_A"},
    ).json()
    with db.get_conn() as conn:
        assert db.count_recent_water_reports(conn, "pune") == 0
    client.post(f"/api/coordinator/reports/{report['id']}/decision", json={"decision": "verify"})
    with db.get_conn() as conn:
        assert db.count_recent_water_reports(conn, "pune") == 1
        conn.execute("UPDATE community_reports SET created_at = '2020-01-01T00:00:00Z'")
        assert db.count_recent_water_reports(conn, "pune") == 0
    assert client.get("/api/citizen/reports?location=pune").json()["reports"] == []


def test_demo_report_does_not_change_live_weather(client):
    from backend import db

    sample = {
        "location": "mumbai",
        "device_id": "sample1",
        "report_type": "no_water",
        "is_simulated": True,
    }
    r = client.post("/api/reports", json=sample).json()
    assert r["is_simulated"]
    assert client.post(
        f"/api/coordinator/reports/{r['id']}/decision", json={"decision": "verify"}
    ).is_success
    assert client.get("/api/citizen/reports?location=mumbai").json()["reports"] == []
    assert (
        len(client.get("/api/citizen/reports?location=mumbai&is_simulated=true").json()["reports"])
        == 1
    )
    with db.get_conn() as conn:
        assert db.count_recent_water_reports(conn, "mumbai") == 0
    assert client.post("/api/reports", json={**sample, "is_simulated": False}).status_code == 201
