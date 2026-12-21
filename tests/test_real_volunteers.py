"""Focused pytest tests for real-device /volunteer registration, access control, accept/decline/timeout."""

from __future__ import annotations

import pytest
from backend import db, main
from fastapi.testclient import TestClient


def test_real_volunteer_register_verify_accept_resolve_and_privacy(client: TestClient) -> None:
    # 1. Consent required
    bad_reg = client.post(
        "/api/volunteers/register",
        json={
            "name": "Ravi",
            "phone": "+919800000001",
            "location": "dhule",
            "skills": ["medical"],
            "consent": False,
        },
    )
    assert bad_reg.status_code == 400

    # 2. Valid registration -> inactive until coordinator verifies
    reg = client.post(
        "/api/volunteers/register",
        json={
            "name": "Ravi",
            "phone": "+919800000001",
            "location": "dhule",
            "skills": ["medical"],
            "consent": True,
        },
    )
    assert reg.status_code == 201
    vol = reg.json()
    assert vol["verified"] is False
    assert "access_token" not in vol

    # Unauthenticated access rejected
    assert client.get("/api/volunteer/tasks").status_code == 401
    assert client.get("/api/volunteer/tasks?token=bogus").status_code == 401

    # 3. Coordinator verifies -> receives private, revocable link
    ver = client.post(f"/api/coordinator/volunteers/{vol['id']}/verify")
    assert ver.status_code == 200
    token = ver.json()["access_token"]
    assert ver.json()["access_link"] == f"/volunteer#token={token}"

    assert client.get("/api/volunteer/tasks", params={"token": token}).status_code == 401

    # 4. Citizen submits medical request with phone & GPS
    hr = client.post(
        "/api/help-requests",
        json={
            "location": "dhule",
            "need_type": "medical",
            "contact": "+919911223344",
            "latitude": 20.9042,
            "longitude": 74.7749,
            "client_request_id": "cid_real_1",
            "reporter_name": "Sample Person",
            "landmark": "Sample Park",
            "notes": "Test details",
            "gps_accuracy_m": 20,
        },
    ).json()

    # Assign to verified real volunteer
    assign = client.post(
        f"/api/coordinator/help-requests/{hr['id']}/assign",
        json={"volunteer_id": vol["id"]},
    )
    assert assign.status_code == 200

    # 5. Before Accept: volunteer sees task, but phone & GPS are HIDDEN
    tasks_before = client.get("/api/volunteer/tasks", headers={"X-Volunteer-Token": token}).json()
    assert len(tasks_before["tasks"]) == 1
    assert tasks_before["tasks"][0]["contact"] is None
    assert tasks_before["tasks"][0]["latitude"] is None
    private_fields = ("reporter_name", "landmark", "longitude", "notes", "gps_accuracy_m")
    assert all(tasks_before["tasks"][0].get(field) is None for field in private_fields)
    assert "client_request_id" not in tasks_before["tasks"][0]
    assert client.get("/api/help-requests/cid_real_1/status").json()["status_label"] == "Assigned"

    # 6. Volunteer clicks Accept -> phone & GPS revealed; citizen sees "Accepted"
    acc = client.post(
        f"/api/volunteer/tasks/{hr['id']}/respond",
        headers={"X-Volunteer-Token": token},
        json={"action": "accept"},
    )
    assert acc.status_code == 200
    assert acc.json()["contact"] == "+919911223344"
    assert acc.json()["latitude"] == 20.9042
    assert "client_request_id" not in acc.json()
    assert client.get("/api/help-requests/cid_real_1/status").json()["status_label"] == "Accepted"

    # 7. Volunteer marks Resolved -> citizen sees "Resolved"
    res = client.post(
        f"/api/volunteer/tasks/{hr['id']}/respond",
        headers={"X-Volunteer-Token": token},
        json={"action": "resolve"},
    )
    assert res.status_code == 200
    assert all(res.json().get(field) is None for field in (*private_fields, "latitude", "contact"))
    assert "client_request_id" not in res.json()
    assert client.get("/api/help-requests/cid_real_1/status").json()["status_label"] == "Resolved"

    # 8. Revoking link immediately blocks access
    rev = client.post(f"/api/coordinator/volunteers/{vol['id']}/revoke")
    assert rev.status_code == 200
    assert (
        client.get("/api/volunteer/tasks", headers={"X-Volunteer-Token": token}).status_code == 401
    )


def test_decline_and_3_minute_timeout_return_to_coordinator(client: TestClient) -> None:
    reg = client.post(
        "/api/volunteers/register",
        json={
            "name": "Meera",
            "phone": "+919800000002",
            "location": "nashik",
            "skills": ["rescue"],
            "consent": True,
        },
    ).json()
    token = client.post(f"/api/coordinator/volunteers/{reg['id']}/verify").json()["access_token"]

    hr = client.post(
        "/api/help-requests",
        json={"location": "nashik", "need_type": "rescue", "client_request_id": "cid_nas_1"},
    ).json()
    client.post(
        f"/api/coordinator/help-requests/{hr['id']}/assign", json={"volunteer_id": reg["id"]}
    )

    # Decline returns task to coordinator as 'new'
    dec = client.post(
        f"/api/volunteer/tasks/{hr['id']}/respond",
        headers={"X-Volunteer-Token": token},
        json={"action": "decline"},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "new"
    assert dec.json()["assigned_volunteer_id"] is None
    assert "client_request_id" not in dec.json()

    # Re-assign and simulate 3-minute timeout by backdating assignment_expires_at
    client.post(
        f"/api/coordinator/help-requests/{hr['id']}/assign", json={"volunteer_id": reg["id"]}
    )
    with db.get_conn() as conn:
        conn.execute(
            "UPDATE help_requests SET assignment_expires_at = '2020-01-01T00:00:00Z' WHERE id = ?",
            (hr["id"],),
        )

    ov = client.get("/api/coordinator/overview?location=nashik").json()
    returned = next(r for r in ov["help_requests"] if r["id"] == hr["id"])
    assert returned["status"] == "new"
    assert returned["assigned_volunteer_id"] is None
    assert returned["volunteer_response"] == "timed_out"


def test_volunteer_page_and_sw_exclusion_served(client: TestClient) -> None:
    page = client.get("/volunteer")
    assert page.status_code == 200
    assert 'id="volRegForm"' in page.text

    js = client.get("/static/js/volunteer.js")
    assert js.status_code == 200
    assert "/api/volunteers/register" in js.text

    sw = client.get("/sw.js")
    assert sw.status_code == 200
    assert '"/volunteer"' in sw.text


def test_volunteer_panel_tabs_lifecycle_and_pin_guard(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Enforce coordinator PIN
    monkeypatch.setattr(main, "COORDINATOR_PIN", "secret-pin")
    assert client.get("/api/coordinator/overview").status_code == 401
    hdr = {"X-Coordinator-Pin": "secret-pin"}

    # 1. Register -> Pending
    reg = client.post(
        "/api/volunteers/register",
        json={
            "name": "Priya Verma",
            "phone": "+919800000022",
            "location": "mumbai",
            "skills": ["medical"],
            "consent": True,
        },
    ).json()
    vid = reg["id"]

    ov1 = client.get("/api/coordinator/overview?location=mumbai", headers=hdr).json()
    assert ov1["volunteer_counts"]["pending"] >= 1
    v_row1 = next(v for v in ov1["volunteers"] if v["id"] == vid)
    assert v_row1["status"] == "pending"
    assert v_row1["location_name"] == "Mumbai"
    assert any(v["is_demo"] for v in ov1["volunteers"])

    # Cannot assign while Pending
    hr = client.post(
        "/api/help-requests", json={"location": "mumbai", "need_type": "medical"}
    ).json()
    assert (
        client.post(
            f"/api/coordinator/help-requests/{hr['id']}/assign",
            headers=hdr,
            json={"volunteer_id": vid},
        ).status_code
        == 400
    )

    # 2. Verify -> Available
    assert client.post(f"/api/coordinator/volunteers/{vid}/verify", headers=hdr).status_code == 200
    ov2 = client.get("/api/coordinator/overview?location=mumbai", headers=hdr).json()
    v_row2 = next(v for v in ov2["volunteers"] if v["id"] == vid)
    assert v_row2["status"] == "available"
    assert ov2["volunteer_counts"]["pending"] == ov1["volunteer_counts"]["pending"] - 1

    # 3. Assign -> Busy
    assert (
        client.post(
            f"/api/coordinator/help-requests/{hr['id']}/assign",
            headers=hdr,
            json={"volunteer_id": vid},
        ).status_code
        == 200
    )
    ov3 = client.get("/api/coordinator/overview?location=mumbai", headers=hdr).json()
    v_row3 = next(v for v in ov3["volunteers"] if v["id"] == vid)
    assert v_row3["status"] == "busy"
    assert ov3["volunteer_counts"]["busy"] >= 1

    # 4. Resolve -> Available again
    assert (
        client.patch(
            f"/api/coordinator/help-requests/{hr['id']}",
            headers=hdr,
            json={"status": "resolved"},
        ).status_code
        == 200
    )
    ov4 = client.get("/api/coordinator/overview?location=mumbai", headers=hdr).json()
    v_row4 = next(v for v in ov4["volunteers"] if v["id"] == vid)
    assert v_row4["status"] == "available"
    c4 = ov4["volunteer_counts"]
    assert c4["pending"] + c4["available"] + c4["busy"] + c4["revoked"] == c4["all"]
    assert c4["all"] == len(ov4["volunteers"])

    # Coordinator HTML exposes /volunteer link and Inactive / Rejected tab
    coord_html = client.get("/coordinator").text
    assert 'href="/volunteer"' in coord_html
    assert 'id="vtabRevoked"' in coord_html


def test_revoking_busy_volunteer_returns_request_for_review(client: TestClient) -> None:
    details = {
        "name": "Demo helper",
        "phone": "0000000000",
        "location": "pune",
        "skills": ["water"],
        "consent": True,
    }
    person = client.post("/api/volunteers/register", json=details).json()
    route = f"/api/coordinator/volunteers/{person['id']}"
    token = client.post(f"{route}/verify").json()["access_token"]
    header = {"X-Volunteer-Token": token}
    req = client.post("/api/help-requests", json={"location": "pune", "need_type": "water"}).json()
    assigned = client.post(
        f"/api/coordinator/help-requests/{req['id']}/assign", json={"volunteer_id": person["id"]}
    )
    assert assigned.status_code == 200
    task = f"/api/volunteer/tasks/{req['id']}/respond"
    assert client.post(task, headers=header, json={"action": "resolve"}).status_code == 409
    assert client.post(task, headers=header, json={"action": "accept"}).status_code == 200
    assert client.post(f"{route}/revoke").status_code == 200
    assert client.get("/api/volunteer/tasks", headers=header).status_code == 401
    item = client.get("/api/coordinator/overview?location=pune").json()["help_requests"][0]
    assert item["id"] == req["id"]
    assert item["status"] == "new"
    assert item["assigned_volunteer_id"] is None
    assert item["escalate"] is True
    assert item["volunteer_response"] == "revoked"
