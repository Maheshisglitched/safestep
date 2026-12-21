"""Focused Phase 3 pytest tests: Gemini planner+communicator, validation, fallback, PII safety."""

from __future__ import annotations

import json

import pytest
from backend import config
from backend.pipeline import communicator as comm_mod
from fastapi.testclient import TestClient


def test_gemini_valid_response_and_unverified_template_gate(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured_prompts: list[str] = []

    def fake_call(prompt: str, api_key: str, model_name: str) -> str:
        captured_prompts.append(prompt)
        return json.dumps(
            {
                "action_ids": [
                    "ff_higher_ground",
                    "ff_avoid_water",
                    "ff_check_neighbors",
                ],
                "planner_reason": "Prioritizes immediate escape, water safety, and elderly neighbors.",
                "intro": {
                    "en": "GEMINI_INTRO_EN: Heavy rain risk detected — stay safe.",
                    "hi": "GEMINI_INTRO_HI: भारी बारिश का खतरा है।",
                    "mr": "GEMINI_INTRO_MR: मुसळधार पावसाचा धोका आहे.",
                },
            }
        )

    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key-not-real")
    monkeypatch.setattr(comm_mod, "_call_gemini", fake_call)

    # Seed a help request containing PII — MUST NEVER be sent to Gemini.
    client.post(
        "/api/help-requests",
        json={
            "location": "dhule",
            "need_type": "rescue",
            "reporter_name": "SECRET_PERSON_NAME",
            "contact": "9999988888",
            "landmark": "Private Lane 42",
        },
    )

    res = client.post(
        "/api/pipeline/run",
        json={"location": "dhule", "simulate_scenario": "flash_flood"},
    )
    assert res.status_code == 200
    plan = res.json()
    assert plan["used_gemini"] is True
    assert plan["risk_level"] == "Severe"
    assert plan["status"] == "pending_approval"
    assert plan["action_ids"] == ["ff_higher_ground", "ff_avoid_water", "ff_check_neighbors"]
    assert "Prioritizes immediate escape" in plan["planner_reason"]
    assert len(plan["pipeline_steps"]) == 5

    # Action text must stay VERBATIM from playbook.json
    pb_map = config.get_playbook_actions_map()
    assert (
        plan["messages"]["en"]["actions"][2]["text"] == pb_map["ff_check_neighbors"]["text"]["en"]
    )

    # PII MUST NOT appear in the prompt sent to Gemini
    assert captured_prompts
    assert "SECRET_PERSON_NAME" not in captured_prompts[0]
    assert "9999988888" not in captured_prompts[0]
    assert "Private Lane 42" not in captured_prompts[0]

    # CRITICAL: Unverified citizen view must ONLY return template content, NEVER Gemini intro
    citizen_before = client.get("/api/citizen/plan?location=dhule&mode=simulated&lang=en").json()
    assert citizen_before["verified"] is False
    assert citizen_before["used_gemini"] is False
    assert "GEMINI_INTRO_EN" not in citizen_before["summary"]

    # After coordinator approves, citizen sees the verified Gemini intro + playbook actions
    approve = client.post(
        f"/api/coordinator/plans/{plan['id']}/decision",
        json={"decision": "approve"},
    )
    assert approve.status_code == 200
    citizen_after = client.get("/api/citizen/plan?location=dhule&mode=simulated&lang=en").json()
    assert citizen_after["verified"] is True
    assert citizen_after["used_gemini"] is True
    assert "GEMINI_INTRO_EN" in citizen_after["summary"]


def test_gemini_invalid_id_falls_back_to_templates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key-not-real")
    monkeypatch.setattr(
        comm_mod,
        "_call_gemini",
        lambda *_args: json.dumps(
            {
                "action_ids": ["invented_id", "ff_higher_ground", "ff_avoid_water"],
                "planner_reason": "test",
                "intro": {"en": "hi", "hi": "नमस्ते", "mr": "नमस्कार"},
            }
        ),
    )
    out = comm_mod.plan_and_communicate("Dhule", "Severe", "flash_flood", ["Heavy rain"])
    assert out["used_gemini"] is False
    assert "disallowed action ID" in out["fallback_reason"]
    assert len(out["action_ids"]) == 3


def test_gemini_bad_json_and_missing_key_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    # Missing key
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    out1 = comm_mod.plan_and_communicate("Delhi", "High", "smog", ["High PM2.5"])
    assert out1["used_gemini"] is False
    assert "not configured" in out1["fallback_reason"]

    # Malformed JSON
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key-not-real")
    monkeypatch.setattr(comm_mod, "_call_gemini", lambda *_args: "{not valid json!!!")
    out2 = comm_mod.plan_and_communicate("Delhi", "High", "smog", ["High PM2.5"])
    assert out2["used_gemini"] is False
    assert out2["fallback_reason"]
