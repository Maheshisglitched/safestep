"""Focused pytest tests for demo volunteer suggestions, confirmation, and lifecycle."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_volunteer_suggest_confirm_assign_resolve_and_audit(client: TestClient) -> None:
    # 1. Create a rescue help request in Dhule -> status is New (open), NOT auto-assigned
    req = client.post(
        "/api/help-requests",
        json={"location": "dhule", "need_type": "rescue"},
    ).json()
    assert req["assigned_volunteer_id"] is None

    # 2. Overview suggests available demo volunteer matching 'rescue' skill with reason
    ov1 = client.get("/api/coordinator/overview?location=dhule").json()
    hr1 = ov1["help_requests"][0]
    sv = hr1["suggested_volunteer"]
    assert sv is not None
    assert sv["is_demo"] is True
    assert "rescue" in sv["skills"]
    assert "rescue" in sv["reason"]

    # 3. Coordinator explicitly confirms assignment -> status becomes 'assigned'
    assigned = client.post(
        f"/api/coordinator/help-requests/{req['id']}/assign",
        json={"volunteer_id": sv["volunteer_id"]},
    )
    assert assigned.status_code == 200
    assert assigned.json()["status"] == "assigned"
    assert assigned.json()["status_label"] == "Assigned"
    assert assigned.json()["assigned_volunteer_id"] == sv["volunteer_id"]

    # 4. Double-assigning the same busy volunteer to another request returns 409 Conflict
    req2 = client.post(
        "/api/help-requests",
        json={"location": "dhule", "need_type": "rescue"},
    ).json()
    conflict = client.post(
        f"/api/coordinator/help-requests/{req2['id']}/assign",
        json={"volunteer_id": sv["volunteer_id"]},
    )
    assert conflict.status_code == 409

    # 5. Resolving the first request frees the volunteer again
    resolved = client.patch(
        f"/api/coordinator/help-requests/{req['id']}",
        json={"status": "resolved"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["status_label"] == "Resolved"

    ov2 = client.get("/api/coordinator/overview?location=dhule").json()
    actions = [a["action"] for a in ov2["audit_log"]]
    assert "help_request_created" in actions
    assert "volunteer_assigned" in actions
    assert "help_request_updated" in actions
    # Volunteer is now available again
    vol_state = {v["id"]: v["available"] for v in ov2["volunteers"]}
    assert vol_state[sv["volunteer_id"]] is True


def test_escalation_when_no_volunteer_available_and_citizen_privacy(client: TestClient) -> None:
    # Pune has exactly 2 demo volunteers -> create 3 requests and assign both.
    r1 = client.post(
        "/api/help-requests",
        json={"location": "pune", "need_type": "medical", "client_request_id": "cid_pune_1"},
    ).json()
    r2 = client.post(
        "/api/help-requests",
        json={"location": "pune", "need_type": "water", "client_request_id": "cid_pune_2"},
    ).json()
    # Before coordinator confirmation, citizen sees 'Sent', NEVER 'Accepted' or volunteer info
    st_before = client.get("/api/help-requests/cid_pune_1/status").json()
    assert st_before["status_label"] == "Sent"
    assert "volunteer" not in str(st_before).lower()

    client.post(
        f"/api/coordinator/help-requests/{r1['id']}/assign", json={"volunteer_id": "vol_pun_1"}
    )
    client.post(
        f"/api/coordinator/help-requests/{r2['id']}/assign", json={"volunteer_id": "vol_pun_2"}
    )

    # Assigned but not yet accepted by volunteer -> citizen sees 'Assigned', never 'Accepted'
    st_pending = client.get("/api/help-requests/cid_pune_1/status").json()
    assert st_pending["status_label"] == "Assigned"
    assert st_pending["accepted"] is False
    assert "volunteer" not in str(st_pending).lower()
    assert "help is coming" not in str(st_pending).lower()

    # 3rd request has NO available volunteer -> escalate=True & sorted to the very top
    r3 = client.post(
        "/api/help-requests",
        json={"location": "pune", "need_type": "other", "client_request_id": "cid_pune_3"},
    ).json()
    ov = client.get("/api/coordinator/overview?location=pune").json()
    top = ov["help_requests"][0]
    assert top["id"] == r3["id"]
    assert top["escalate"] is True
    assert top["suggested_volunteer"] is None
