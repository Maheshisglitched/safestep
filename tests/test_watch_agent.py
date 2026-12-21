"""Focused pytest tests for the 15-minute Watch Agent and activity timeline."""

from __future__ import annotations

import pytest
from backend import config, main
from backend.pipeline import sense as sense_mod
from fastapi.testclient import TestClient


def test_watch_agent_drafts_severe_never_publishes_dedupes_and_handles_missing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_live(loc):
        if loc["id"] == "dhule":
            return {
                "temperature_c": 27.0,
                "apparent_temperature_c": 30.0,
                "rain_mm_next_6h": 70.0,
                "rain_mm_24h": 120.0,
                "wind_gust_kmh": 50.0,
                "pm2_5_24h_avg_ugm3": 30.0,
            }
        raise RuntimeError("Open-Meteo unreachable")

    monkeypatch.setattr(sense_mod, "_fetch_live_open_meteo", fake_live)

    # Run cycle #1 via "Run now" endpoint
    r1 = client.post("/api/coordinator/watch/run")
    assert r1.status_code == 200
    assert r1.json()["checked"] == 8

    ov1 = client.get("/api/coordinator/overview").json()
    assert ov1["watch_interval_minutes"] == config.WATCH_INTERVAL_SECONDS // 60

    # Dhule must be drafted as pending_approval (NEVER auto-published)
    dhule_pending = [p for p in ov1["pending_plans"] if p["location"] == "dhule"]
    assert len(dhule_pending) == 1
    assert dhule_pending[0]["risk_level"] == "Severe"
    assert dhule_pending[0]["status"] == "pending_approval"

    # Missing locations must be recorded as Data unavailable (NEVER Low)
    pune_events = [e for e in ov1["watch_events"] if e["location"] == "pune"]
    assert pune_events[0]["new_risk"] == "Data unavailable"
    assert "never treated as Low" in pune_events[0]["what_it_decided"]

    # Every timeline event has all 4 explanation fields
    ev = ov1["watch_events"][0]
    assert ev["what_it_saw"]
    assert ev["what_it_decided"]
    assert ev["why"]
    assert ev["needs_human"]

    # Run cycle #2 -> MUST NOT create duplicate pending plan for Dhule
    r2 = client.post("/api/coordinator/watch/run")
    assert r2.status_code == 200
    ov2 = client.get("/api/coordinator/overview?location=dhule").json()
    assert len(ov2["pending_plans"]) == 1
    latest_dhule_ev = ov2["watch_events"][0]
    assert "no duplicate" in latest_dhule_ev["what_it_decided"]

    # Watch status exposes interval and timestamps
    ws = ov2["watch_status"]
    assert ws["interval_seconds"] == config.WATCH_INTERVAL_SECONDS
    assert ws["last_check_at"] is not None
    assert ws["next_check_at"] is not None


def test_watch_agent_gemini_only_on_change_and_continues_after_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def fake_comm(location_name, risk_level, primary_hazard, reasons):
        calls.append(f"{location_name}:{risk_level}:{primary_hazard}")
        return {
            "action_ids": ["ff_higher_ground", "ff_avoid_water", "ff_emergency_kit"],
            "messages": {
                lang: {"headline": location_name, "summary": "ok", "actions": []}
                for lang in ("en", "hi", "mr")
            },
            "template_messages": {
                lang: {"headline": location_name, "summary": "ok", "actions": []}
                for lang in ("en", "hi", "mr")
            },
            "used_gemini": True,
            "planner_reason": "test",
            "fallback_reason": None,
        }

    def fake_live(loc):
        if loc["id"] == "mumbai":
            raise ValueError("Unexpected parser crash")
        return {
            "temperature_c": 27.0,
            "apparent_temperature_c": 30.0,
            "rain_mm_next_6h": 70.0,
            "rain_mm_24h": 120.0,
            "wind_gust_kmh": 50.0,
            "pm2_5_24h_avg_ugm3": 30.0,
        }

    monkeypatch.setattr(main, "plan_and_communicate", fake_comm)
    monkeypatch.setattr(sense_mod, "_fetch_live_open_meteo", fake_live)

    # First run: risk changed from None -> Severe for 7 locations (Mumbai failed, loop continued)
    r1 = client.post("/api/coordinator/watch/run")
    assert r1.status_code == 200
    assert r1.json()["checked"] == 8
    first_count = len(calls)
    assert first_count == 7

    # Second run with identical risk/hazard: Gemini MUST be skipped
    r2 = client.post("/api/coordinator/watch/run")
    assert r2.status_code == 200
    assert len(calls) == first_count


def test_first_check_and_deadline(client, monkeypatch):
    from datetime import timedelta

    from backend.pipeline import watch_agent as watcher

    now = watcher.clock()
    monkeypatch.setattr(watcher, "clock", lambda: now)
    monkeypatch.setattr(watcher, "_state", {})
    monkeypatch.setattr(config, "WATCH_INTERVAL_SECONDS", 900)
    watcher.schedule(True)
    assert not watcher.due()
    state = client.get("/api/watch/status").json()
    assert state["enabled"] and state["total"] == 8 and state["next_check_at"]
    assert "watch_events" not in state
    now += timedelta(seconds=15)
    assert watcher.due()
    monkeypatch.setattr(
        sense_mod,
        "_fetch_live_open_meteo",
        lambda loc: dict(sense_mod.SIMULATED_SCENARIOS["clear"]),
    )
    assert len(watcher.run_watch_cycle(main._execute_pipeline, "timer")) == 8
    state = client.get("/api/watch/status").json()
    assert state["fresh"] == state["checked"] == 8 and not state["running"]
    assert state["trigger"] == "scheduled"
    assert not watcher.due()
    now += timedelta(seconds=900)
    assert watcher.due()
    assert client.post("/api/coordinator/watch/run").json()["checked"] == 8
    assert not watcher.due()
    watcher.schedule(False)
    assert client.get("/api/watch/status").json()["next_check_at"] is None


def test_overlapping_run_refused(client):
    from backend.pipeline import watch_agent as watcher

    with watcher._cycle_lock:
        assert client.post("/api/coordinator/watch/run").status_code == 409
