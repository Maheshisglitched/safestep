"""Focused pytest tests for role filtering (Resident, Commuter, Farmer, Elderly)."""

from __future__ import annotations

import pytest
from backend.pipeline.planner import select_actions_for_role
from fastapi.testclient import TestClient


@pytest.mark.parametrize("role", ["resident", "commuter", "farmer", "elderly"])
@pytest.mark.parametrize("hazard", ["general", "flash_flood", "heatwave", "smog", "water_scarcity"])
def test_every_role_gets_three_playbook_actions(role: str, hazard: str) -> None:
    actions = select_actions_for_role(primary_hazard=hazard, role=role, count=3)
    assert len(actions) == 3
    ids = [a["id"] for a in actions]
    assert len(set(ids)) == 3
    for action in actions:
        assert role in action["roles"]
        assert all(action["text"].get(lang) for lang in ("en", "hi", "mr"))


def test_role_never_changes_risk_level_or_approval_gate(client: TestClient) -> None:
    res = client.post(
        "/api/pipeline/run",
        json={"location": "dhule", "simulate_scenario": "flash_flood"},
    )
    assert res.status_code == 200

    # All 4 roles see the exact same Severe risk level and unverified status.
    farmer = client.get(
        "/api/citizen/plan?location=dhule&mode=simulated&lang=en&role=farmer"
    ).json()
    commuter = client.get(
        "/api/citizen/plan?location=dhule&mode=simulated&lang=mr&role=commuter"
    ).json()
    elderly = client.get(
        "/api/citizen/plan?location=dhule&mode=simulated&lang=hi&role=elderly"
    ).json()

    assert farmer["risk_level"] == commuter["risk_level"] == elderly["risk_level"] == "Severe"
    assert farmer["verified"] is False
    assert commuter["verified"] is False
    assert elderly["verified"] is False
    assert len(farmer["actions"]) == 3
    assert len(commuter["actions"]) == 3
    assert len(elderly["actions"]) == 3
    assert "ff_farmer_livestock" in farmer["action_ids"]
    assert "ff_commuter_routes" in commuter["action_ids"]


def test_coordinator_approval_covers_actions_for_every_role(client: TestClient) -> None:
    res = client.post(
        "/api/pipeline/run",
        json={"location": "mumbai", "simulate_scenario": "heatwave"},
    )
    assert res.status_code == 200
    plan = res.json()
    assert set(plan["role_action_ids"].keys()) == {"resident", "commuter", "farmer", "elderly"}
    for ids in plan["role_action_ids"].values():
        assert len(ids) == 3

    # Approve plan -> audit log captures the exact approved actions for all 4 roles.
    approve = client.post(
        f"/api/coordinator/plans/{plan['id']}/decision",
        json={"decision": "approve"},
    )
    assert approve.status_code == 200
    approved_map = approve.json()["role_action_ids"]

    for role in ("resident", "commuter", "farmer", "elderly"):
        citizen = client.get(
            f"/api/citizen/plan?location=mumbai&mode=simulated&lang=en&role={role}"
        ).json()
        assert citizen["verified"] is True
        assert citizen["action_ids"] == approved_map[role]

    ov = client.get("/api/coordinator/overview?location=mumbai").json()
    approve_event = next(a for a in ov["audit_log"] if a["action"] == "plan_approved_and_published")
    assert approve_event["details"]["role_action_ids"] == approved_map
