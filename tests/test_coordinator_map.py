"""Focused pytest tests for coordinator Leaflet map data and citizen page isolation."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_coordinator_overview_returns_location_summaries_and_gps_help(client: TestClient) -> None:
    # Seed simulated flash flood for Dhule only
    client.post(
        "/api/pipeline/run",
        json={"location": "dhule", "simulate_scenario": "flash_flood"},
    )
    # Seed a GPS-tagged help request for Mumbai
    client.post(
        "/api/help-requests",
        json={
            "location": "mumbai",
            "need_type": "medical",
            "latitude": 19.076,
            "longitude": 72.8777,
        },
    )

    overview = client.get("/api/coordinator/overview").json()
    summaries = {s["id"]: s for s in overview["location_summaries"]}
    assert len(summaries) == 8
    assert summaries["dhule"]["risk_level"] == "Severe"
    assert summaries["dhule"]["is_simulated"] is True
    assert summaries["pune"]["risk_level"] == "No data"
    assert overview["help_requests"][0]["latitude"] == 19.076


def test_leaflet_on_coordinator_and_citizen_india_map(client: TestClient) -> None:
    coord_html = client.get("/coordinator").text
    assert "leaflet" in coord_html.lower()
    assert 'id="coordMap"' in coord_html
    assert 'id="mapFallback"' in coord_html

    citizen_html = client.get("/").text
    assert "/static/vendor/leaflet/leaflet.js" in citizen_html
    assert "/static/js/india_map.js" in citizen_html

    sw_js = client.get("/sw.js").text
    assert "openstreetmap" not in sw_js.lower()
    assert '"/coordinator"' in sw_js
