"""Focused Phase 2 pytest tests: live Open-Meteo fallback, cache age, dedupe, and isolation."""

from __future__ import annotations

import pytest
from backend.pipeline import sense as sense_mod
from fastapi.testclient import TestClient


def test_live_failure_with_no_cache_returns_data_unavailable(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_loc):
        raise RuntimeError("Open-Meteo timeout")

    monkeypatch.setattr(sense_mod, "_fetch_live_open_meteo", boom)

    res = client.get("/api/citizen/plan?location=pune&lang=en&refresh=true")
    assert res.status_code == 200
    data = res.json()
    assert data["risk_level"] == "Data unavailable"
    assert data["risk_level"] != "Low"
    assert data["data_source"] == "unavailable"


def test_live_failure_uses_cached_live_snapshot_never_simulated(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Seed a real live snapshot for Pune
    monkeypatch.setattr(
        sense_mod,
        "_fetch_live_open_meteo",
        lambda _loc: {
            "temperature_c": 31.0,
            "apparent_temperature_c": 32.0,
            "rain_mm_next_6h": 0.0,
            "rain_mm_24h": 0.0,
            "wind_gust_kmh": 12.0,
            "pm2_5_24h_avg_ugm3": 150.0,
            "monsoon_current_mm": 400.0,
            "monsoon_10yr_avg_mm": 420.0,
            "monsoon_deficit_pct": 4.8,
            "monsoon_year": 2026,
        },
    )
    live_res = client.get("/api/citizen/plan?location=pune&lang=en&refresh=true")
    assert live_res.status_code == 200
    assert live_res.json()["data_source"] == "live"
    assert live_res.json()["primary_hazard"] == "smog"

    # 2. Trigger simulated flash flood for Pune
    sim_res = client.post(
        "/api/pipeline/run",
        json={"location": "pune", "simulate_scenario": "flash_flood"},
    )
    assert sim_res.status_code == 200
    sim_plan_id = sim_res.json()["id"]

    # 3. Now Open-Meteo fails -> must fall back to cached LIVE smog snapshot, NOT simulated flash flood
    def boom(_loc):
        raise RuntimeError("Network down")

    monkeypatch.setattr(sense_mod, "_fetch_live_open_meteo", boom)
    cached_res = client.get("/api/citizen/plan?location=pune&lang=en&refresh=true")
    assert cached_res.status_code == 200
    cached = cached_res.json()
    assert cached["data_source"] == "cached"
    assert cached["primary_hazard"] == "smog"
    assert cached["is_simulated"] is False
    assert cached["cache_age_minutes"] is not None

    # 4. Simulated plan must still exist untouched in coordinator overview
    overview = client.get("/api/coordinator/overview?location=pune").json()
    sim_ids = [p["id"] for p in overview["pending_plans"] if p["is_simulated"]]
    assert sim_plan_id in sim_ids


def test_no_duplicate_pending_plans_for_same_location_and_hazard(
    client: TestClient,
) -> None:
    r1 = client.post(
        "/api/pipeline/run",
        json={"location": "nashik", "simulate_scenario": "flash_flood"},
    )
    r2 = client.post(
        "/api/pipeline/run",
        json={"location": "nashik", "simulate_scenario": "flash_flood"},
    )
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json()["id"] == r2.json()["id"]

    overview = client.get("/api/coordinator/overview?location=nashik").json()
    pending_ff = [p for p in overview["pending_plans"] if p["primary_hazard"] == "flash_flood"]
    assert len(pending_ff) == 1
