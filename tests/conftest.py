"""Per-test isolated SQLite, local-only data and role-aware HTTP clients."""

import secrets
from pathlib import Path

import httpx
import pytest
from backend import config, db, main
from fastapi.testclient import TestClient


@pytest.fixture
def public_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    test_db = tmp_path / "safestep.db"
    monkeypatch.setattr(db, "DATABASE_PATH", test_db)
    monkeypatch.setattr(config, "DATABASE_PATH", test_db)
    monkeypatch.setattr(main, "COORDINATOR_PIN", secrets.token_hex(16))
    monkeypatch.setattr(config, "COORDINATOR_PIN", main.COORDINATOR_PIN)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setenv("WATCH_AGENT_ENABLED", "false")

    def no_network(_transport, _request):
        raise RuntimeError("Tests use mocked environmental data only.")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", no_network)
    db.init_db(test_db)
    return TestClient(main.app)


@pytest.fixture
def client(public_client: TestClient) -> TestClient:
    """Authenticate coordinator calls while preserving public/volunteer behavior."""
    pin = main.COORDINATOR_PIN

    def attach_coordinator_pin(request):
        if (
            request.url.path.startswith("/api/coordinator/")
            or request.url.path == "/api/pipeline/run"
        ):
            request.headers.setdefault("X-Coordinator-Pin", pin)

    # Leave the public_client fixture independent for tests that use both roles.
    authenticated = TestClient(main.app)
    authenticated.event_hooks["request"].append(attach_coordinator_pin)
    return authenticated
