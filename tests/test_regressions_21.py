"""Regression tests for SafeStep 2.1 stability, caching, and auth fixes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
from backend import config, main
from backend.pipeline import sense
from fastapi.testclient import TestClient

IST = timezone(timedelta(hours=5, minutes=30))


def test_static_and_index_send_no_cache_header(public_client: TestClient) -> None:
    for path in ("/", "/static/css/home.css", "/static/js/citizen.js", "/sw.js"):
        resp = public_client.get(path)
        assert resp.status_code == 200, path
        assert resp.headers.get("cache-control") == "no-cache", path


def test_service_worker_uses_network_first_for_shell(public_client: TestClient) -> None:
    body = public_client.get("/sw.js").text
    assert 'CACHE_VERSION = "safestep-shell-v28"' in body
    assert "caches.match(event.request)" in body
    # Ensure static shell fetch tries network before falling back to cache.
    static_block = body.split("if (APP_SHELL.includes(url.pathname))", 1)[1]
    assert static_block.index("fetch(event.request)") < static_block.index("caches.match(event.request)")


def test_coordinator_pin_trims_whitespace_without_weakening_auth(
    public_client: TestClient, monkeypatch
) -> None:
    monkeypatch.setattr(main, "COORDINATOR_PIN", "12345678")
    monkeypatch.setattr(config, "COORDINATOR_PIN", "12345678")

    ok = public_client.get(
        "/api/coordinator/overview", headers={"X-Coordinator-Pin": "  12345678 \n"}
    )
    assert ok.status_code == 200

    bad = public_client.get(
        "/api/coordinator/overview", headers={"X-Coordinator-Pin": "87654321"}
    )
    assert bad.status_code == 401


def test_live_fetch_succeeds_even_when_archive_times_out(public_client: TestClient, monkeypatch) -> None:
    now = datetime.now(IST).replace(tzinfo=None, second=0, microsecond=0)
    at_hour = now.replace(minute=0)
    offsets = range(-24, 26)
    timestamps = [(at_hour + timedelta(hours=i)).isoformat(timespec="minutes") for i in offsets]

    weather = {
        "utc_offset_seconds": 19800,
        "current": {
            "temperature_2m": 29.4,
            "apparent_temperature": 31.0,
            "time": now.isoformat(timespec="minutes"),
            "weather_code": 1,
            "precipitation": 0.0,
            "relative_humidity_2m": 62,
            "wind_speed_10m": 12,
            "wind_direction_10m": 220,
            "wind_gusts_10m": 20,
            "cloud_cover": 25,
            "is_day": 1,
        },
        "hourly": {"time": timestamps, "precipitation": [0.0] * len(timestamps)},
    }
    air = {"hourly": {"time": timestamps, "pm2_5": [24.0] * len(timestamps)}}

    def fake_get(request: httpx.Request) -> httpx.Response:
        url = str(request.url).split("?")[0]
        if url == sense.ARCHIVE_URL:
            raise httpx.ReadTimeout("Archive timed out")
        if url == sense.FORECAST_URL:
            return httpx.Response(200, json=weather)
        if url == sense.AIR_QUALITY_URL:
            return httpx.Response(200, json=air)
        raise AssertionError(f"Unexpected URL: {url}")

    base_client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: base_client(transport=httpx.MockTransport(fake_get), **kwargs),
    )

    result = sense.sense(config.get_location("mumbai"))
    assert result["source"] == "live"
    assert result["metrics"]["temperature_c"] == 29.4
    assert result["metrics"]["pm2_5_24h_avg_ugm3"] == 24.0
    assert "monsoon_deficit_pct" not in result["metrics"]


def test_india_regions_endpoint_returns_all_states_and_districts(
    public_client: TestClient,
) -> None:
    resp = public_client.get("/api/india/regions")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_states_uts"] == 36
    assert data["total_districts"] >= 720
    names = {r["name"] for r in data["regions"]}
    assert "Maharashtra" in names
    assert "Ladakh" in names
    assert "Andaman and Nicobar Islands (UT)" in names
    assert len(data["monitored_locations"]) == 8


def test_location_based_emergency_broadcast_lifecycle(
    public_client: TestClient, monkeypatch
) -> None:
    monkeypatch.setattr(main, "COORDINATOR_PIN", "12345678")
    monkeypatch.setattr(config, "COORDINATOR_PIN", "12345678")
    headers = {"X-Coordinator-Pin": "12345678"}

    # Unauthenticated send must fail closed.
    assert (
        public_client.post(
            "/api/coordinator/broadcast",
            json={"location": "mumbai", "severity": "Severe", "title": "Flood", "message": "Test"},
        ).status_code
        == 401
    )

    # Coordinator sends Mumbai-only severe flood alert.
    created = public_client.post(
        "/api/coordinator/broadcast",
        headers=headers,
        json={
            "location": "mumbai",
            "severity": "Severe",
            "title": "Flash flood alert",
            "message": "Move to higher ground immediately.",
        },
    )
    assert created.status_code == 201
    bid = created.json()["id"]

    # Citizens in Mumbai see it; citizens in Pune do not.
    mum = public_client.get("/api/citizen/broadcasts?location=mumbai").json()["broadcasts"]
    pun = public_client.get("/api/citizen/broadcasts?location=pune").json()["broadcasts"]
    assert any(b["id"] == bid for b in mum)
    assert not any(b["id"] == bid for b in pun)

    # Cancel stops it immediately.
    cancel = public_client.post(f"/api/coordinator/broadcasts/{bid}/cancel", headers=headers)
    assert cancel.status_code == 200
    after = public_client.get("/api/citizen/broadcasts?location=mumbai").json()["broadcasts"]
    assert not any(b["id"] == bid for b in after)


def test_auto_assign_nearby_volunteer_and_toggle(
    public_client: TestClient, monkeypatch
) -> None:
    monkeypatch.setattr(main, "COORDINATOR_PIN", "12345678")
    monkeypatch.setattr(config, "COORDINATOR_PIN", "12345678")
    monkeypatch.setattr(main, "_auto_assign_enabled", False)
    headers = {"X-Coordinator-Pin": "12345678"}

    # Register and verify a real volunteer in Mumbai with water skill.
    reg = public_client.post(
        "/api/volunteers/register",
        json={
            "name": "Auto Match Volunteer",
            "phone": "0000000000",
            "location": "mumbai",
            "skills": ["water"],
            "consent": True,
        },
    )
    assert reg.status_code == 201
    vid = reg.json()["id"]
    ver = public_client.post(f"/api/coordinator/volunteers/{vid}/verify", headers=headers)
    assert ver.status_code == 200

    # Create an open water request in Mumbai.
    req = public_client.post("/api/help-requests", json={"location": "mumbai", "need_type": "water"})
    assert req.status_code == 201
    assert req.json()["status"] == "open"

    # One-click auto-assign prioritizes the verified real volunteer in Mumbai.
    res = public_client.post("/api/coordinator/help-requests/auto-assign", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["assigned_count"] == 1
    assert body["assigned"][0]["volunteer_id"] == vid
    assert body["assigned"][0]["distance_km"] == 0.0

    # Toggle auto-assign ON -> new requests are allocated immediately on arrival.
    tog = public_client.post(
        "/api/coordinator/auto-assign/toggle", headers=headers, json={"enabled": True}
    )
    assert tog.status_code == 200
    assert tog.json()["enabled"] is True

    # Reset toggle back OFF for clean test isolation.
    monkeypatch.setattr(main, "_auto_assign_enabled", False)


def test_mobile_sidebar_drawer_and_assets_served(public_client: TestClient) -> None:
    html = public_client.get("/").text
    for marker in (
        'id="menuToggle"',
        'id="mobileDrawer"',
        'id="drawerBackdrop"',
        'id="drawerClose"',
        'id="mobileLanguage"',
        'id="mobileWatchClock"',
        'id="mobileAlarmBtn"',
        "/static/css/mobile_sidebar.css",
        "/static/js/mobile_nav.js",
    ):
        assert marker in html, marker
    assert public_client.get("/static/css/mobile_sidebar.css").status_code == 200
    assert public_client.get("/static/js/mobile_nav.js").status_code == 200
