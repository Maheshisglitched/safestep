"""Regressions for mode isolation, human review, expiry, and withdrawal."""

from datetime import UTC, datetime, timedelta

import pytest
from backend import db
from backend.pipeline import sense
from fastapi.testclient import TestClient

SIM_VIEW = "/api/citizen/plan?location=mumbai&mode=simulated"
LIVE_VIEW = "/api/citizen/plan?location=mumbai&mode=live"
OVERVIEW = "/api/coordinator/overview?location=mumbai"


def simulate(client: TestClient, scenario: str = "flash_flood") -> int:
    res = client.post(
        "/api/pipeline/run",
        json={"location": "mumbai", "simulate_scenario": scenario},
    )
    assert res.status_code == 200
    return res.json()["id"]


def approve(client: TestClient, pid: int) -> None:
    res = client.post(f"/api/coordinator/plans/{pid}/decision", json={"decision": "approve"})
    assert res.status_code == 200
    assert res.json()["status"] == "published"


def test_empty_simulation_does_not_fall_back_to_live(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unexpected_fetch(_loc):
        pytest.fail("Simulated mode requested live environmental data")

    monkeypatch.setattr(sense, "_fetch_live_open_meteo", unexpected_fetch)
    response = client.get(SIM_VIEW)
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "unavailable"
    assert result["risk_level"] == "Data unavailable"
    assert not result["verified"]


@pytest.mark.parametrize("scenario", ["flash_flood", "heatwave", "smog", "water_scarcity"])
def test_simulated_weather_data_is_scoped_to_the_plan(client: TestClient, scenario: str) -> None:
    pid = simulate(client, scenario)
    record = client.get(SIM_VIEW).json()
    assert record["plan_id"] == pid
    assert record["scenario"] == scenario
    assert record["data_source"] == "simulated"
    assert record["is_simulated"] is True
    assert not record["stale"]
    assert record["status"] == "pending_approval"
    assert record["verified"] is False
    observed = datetime.fromisoformat(record["observed_at"])
    expires = datetime.fromisoformat(record["expires_at"])
    assert observed <= datetime.now(UTC) < expires
    assert (
        record["metrics"]["temperature_c"] == sense.SIMULATED_SCENARIOS[scenario]["temperature_c"]
    )
    assert record["metrics"]["is_day"] in (0, 1)
    for field in ("weather_code", "humidity_pct", "wind_kmh", "precipitation_mm", "wind_direction"):
        assert record["metrics"][field] is not None

    # No usable environmental API, so a live view can never inherit the sample weather.
    live = client.get(LIVE_VIEW).json()
    assert live["data_source"] == "unavailable"
    assert not live["is_simulated"]
    assert live["risk_level"] == "Data unavailable"
    assert client.get(SIM_VIEW).json()["plan_id"] == pid


def test_expired_draft_cannot_be_approved_or_displayed_as_current(client: TestClient) -> None:
    pid = simulate(client)
    expired_at = (datetime.now(UTC) - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    with db.get_conn() as conn:
        conn.execute("UPDATE plans SET expires_at = ? WHERE id = ?", (expired_at, pid))
    decision = client.post(f"/api/coordinator/plans/{pid}/decision", json={"decision": "approve"})
    assert decision.status_code == 409
    citizen = client.get(SIM_VIEW).json()
    assert citizen["status"] == "expired"
    assert citizen["risk_level"] == "Data unavailable"
    assert citizen["stale"] and not citizen["verified"]
    overview = client.get(OVERVIEW).json()
    assert not overview["active_plans"]
    assert not overview["pending_plans"]


def test_cancelling_latest_alert_does_not_reactivate_prior_approval(client: TestClient) -> None:
    first = simulate(client)
    approve(client, first)
    latest = simulate(client, "heatwave")
    assert latest != first
    approve(client, latest)
    active = client.get(OVERVIEW).json()["active_plans"]
    assert [row["id"] for row in active] == [latest]
    assert active[0]["expires_at"]
    assert active[0]["location"] == "mumbai"
    assert active[0]["is_simulated"]
    assert client.post(f"/api/coordinator/plans/{latest}/cancel").status_code == 200
    view = client.get(SIM_VIEW).json()
    assert view["status"] == "cancelled"
    assert view["stale"]
    assert not view["verified"]
    assert view["risk_level"] == "Data unavailable"
    assert view["data_source"] == "unavailable"
    assert not client.get(OVERVIEW).json()["active_plans"]


def test_checkins_apply_to_active_plan_and_correct_city_only(client: TestClient) -> None:
    pid = simulate(client)
    body = {"location": "pune", "plan_id": pid, "device_id": "device_1", "status": "safe"}
    assert client.post("/api/checkins", json=body).status_code == 400
    body["location"] = "mumbai"
    assert client.post("/api/checkins", json=body).status_code == 200
    approve(client, pid)
    assert client.post(f"/api/coordinator/plans/{pid}/cancel").status_code == 200
    body["status"] = "need_help"
    assert client.post("/api/checkins", json=body).status_code == 409
    assert client.get(OVERVIEW).json()["checkin_counts"]["total"] == 0


def test_legacy_plan_without_expiry_is_retired_on_upgrade(client: TestClient) -> None:
    pid = simulate(client)
    approve(client, pid)
    with db.get_conn() as conn:
        conn.execute("UPDATE plans SET expires_at = NULL WHERE id = ?", (pid,))
    db.init_db()
    db.init_db()
    view = client.get(SIM_VIEW).json()
    assert view["plan_id"] == pid
    assert view["status"] == "expired"
    assert not view["verified"]
    assert not view["metrics"]


def test_cached_reading_does_not_reverse_cancellation_or_extend_validity(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    observed = (datetime.now(UTC) - timedelta(minutes=25)).replace(microsecond=0)
    metrics = {
        **sense.SIMULATED_SCENARIOS["heatwave"],
        "observed_at": observed.isoformat().replace("+00:00", "Z"),
    }
    monkeypatch.setattr(sense, "_fetch_live_open_meteo", lambda _loc: metrics)
    initial = client.get(LIVE_VIEW + "&refresh=true").json()
    assert initial["risk_level"] == "Severe"
    assert datetime.fromisoformat(initial["expires_at"]) == observed + timedelta(hours=1)
    approve(client, initial["plan_id"])

    def unavailable(_loc):
        raise RuntimeError("Mock outage")

    monkeypatch.setattr(sense, "_fetch_live_open_meteo", unavailable)
    cached = client.get(LIVE_VIEW + "&refresh=true").json()
    assert cached["data_source"] == "cached"
    assert cached["expires_at"] == initial["expires_at"]
    assert cached["verified"] is True
    assert client.post(f"/api/coordinator/plans/{initial['plan_id']}/cancel").status_code == 200
    cancelled = client.get(LIVE_VIEW + "&refresh=true").json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["risk_level"] == "Data unavailable"
    assert not cancelled["verified"]


def test_automatic_low_risk_is_not_reported_as_human_approved(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        sense,
        "_fetch_live_open_meteo",
        lambda _city: {
            "temperature_c": 25,
            "apparent_temperature_c": 28,
            "rain_mm_next_6h": 0,
            "rain_mm_24h": 0,
            "wind_gust_kmh": 9,
            "pm2_5_24h_avg_ugm3": 15,
        },
    )
    live = client.get(LIVE_VIEW + "&refresh=true").json()
    assert live["risk_level"] == "Low"
    assert live["verified"] is False
    assert live["verification_label"] == "Automated assessment"
    assert not live["used_gemini"]
