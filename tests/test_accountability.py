"""Application contract for local demo access control and citizen request state."""

from uuid import uuid4

import pytest
from backend import main
from fastapi.testclient import TestClient


def test_blank_coordinator_configuration_disables_admin_only(
    public_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(main, "COORDINATOR_PIN", "")
    status = public_client.get("/api/coordinator/auth-status").json()
    assert status["pin_required"] is True
    assert status["configured"] is False
    assert public_client.get("/api/coordinator/overview").status_code == 503
    assert (
        public_client.post(
            "/api/pipeline/run", json={"location": "dhule", "simulate_scenario": "smog"}
        ).status_code
        == 503
    )
    assert public_client.get("/api/locations").status_code == 200
    assert public_client.get("/health").status_code == 200


def test_public_clients_cannot_trigger_admin_workflows(
    public_client: TestClient, client: TestClient
) -> None:
    status = public_client.get("/api/coordinator/auth-status")
    assert status.json()["configured"] is True
    assert main.COORDINATOR_PIN not in status.text
    assert public_client.get("/api/coordinator/overview").status_code == 401
    assert (
        public_client.post(
            "/api/pipeline/run", json={"location": "dhule", "simulate_scenario": "heatwave"}
        ).status_code
        == 401
    )
    assert public_client.post("/api/pipeline/run", json={"location": "dhule"}).status_code == 401
    assert client.get("/api/coordinator/overview").json()["pending_plans"] == []


def test_client_id_required_to_attach_details(public_client: TestClient) -> None:
    owner, other = str(uuid4()), str(uuid4())
    req = public_client.post(
        "/api/help-requests",
        json={"location": "dhule", "need_type": "water", "client_request_id": owner},
    ).json()
    url = f"/api/help-requests/{req['id']}/details"
    details = {"landmark": "Example field", "latitude": 20.9, "longitude": 74.7}
    assert public_client.patch(url, json=details).status_code == 422
    details["client_request_id"] = other
    assert public_client.patch(url, json=details).status_code == 404
    details["client_request_id"] = owner
    assert public_client.patch(url, json=details).status_code == 200
    status = public_client.get(f"/api/help-requests/{owner}/status").json()
    assert status["status_label"] == "Sent"
    assert not {"latitude", "longitude", "contact", "reporter_name", "landmark"} & status.keys()


def test_cancelled_request_is_not_reactivated_by_an_offline_retry(client: TestClient) -> None:
    key = str(uuid4())
    body = {"location": "mumbai", "need_type": "water", "client_request_id": key}
    initial = client.post("/api/help-requests", json=body)
    assert initial.status_code == 201
    assert client.post(f"/api/help-requests/{key}/cancel").status_code == 200
    retry = client.post("/api/help-requests", json=body)
    assert retry.json()["id"] == initial.json()["id"]
    assert retry.json()["status"] == "cancelled"
    status = client.get(f"/api/help-requests/{key}/status").json()
    assert status["status_label"] == "Cancelled"
    assert not status["accepted"]


@pytest.mark.parametrize("need", ["medical", "rescue"])
def test_sensitive_tasks_require_the_corresponding_skill(client: TestClient, need: str) -> None:
    registration = client.post(
        "/api/volunteers/register",
        json={
            "name": "Test volunteer",
            "phone": "0000000000",
            "location": "dhule",
            "skills": ["water"],
            "consent": True,
        },
    )
    assert registration.status_code == 201
    volunteer = registration.json()["id"]
    assert client.post(f"/api/coordinator/volunteers/{volunteer}/verify").status_code == 200
    req = client.post("/api/help-requests", json={"location": "dhule", "need_type": need})
    assignment = client.post(
        f"/api/coordinator/help-requests/{req.json()['id']}/assign",
        json={"volunteer_id": volunteer},
    )
    assert assignment.status_code == 400


def test_sensitive_views_are_not_cached(client: TestClient) -> None:
    for path in ("/coordinator", "/volunteer", "/api/coordinator/overview"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["referrer-policy"] == "no-referrer"
