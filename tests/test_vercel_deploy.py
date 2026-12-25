"""Regression tests for Vercel entrypoint, config, cron auth, and serverless readiness."""

from __future__ import annotations

import importlib
import json
import tomllib
from pathlib import Path

from backend import main as backend_main
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


def test_root_entrypoint_reexports_same_fastapi_app() -> None:
    root_main = importlib.import_module("main")
    assert root_main.app is backend_main.app
    assert "app" in root_main.__all__


def test_pyproject_and_vercel_json_are_valid() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["tool"]["vercel"]["entrypoint"] == "backend.main:app"
    deps = " ".join(pyproject["project"]["dependencies"]).lower()
    assert "fastapi" in deps
    assert "uvicorn" in deps
    assert "httpx" in deps

    vercel_cfg = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
    assert "builds" not in vercel_cfg
    assert "routes" not in vercel_cfg
    crons = vercel_cfg.get("crons", [])
    assert any(c.get("path") == "/api/cron/watch" for c in crons)


def test_health_and_core_routes_ready(public_client: TestClient) -> None:
    health = public_client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert "environment" in body
    assert "database_persistence" in body
    assert "watch_mode" in body

    for path in (
        "/",
        "/coordinator",
        "/volunteer",
        "/api/locations",
        "/api/watch/status",
        "/api/india/regions",
        "/api/citizen/broadcasts",
        "/sw.js",
        "/manifest.webmanifest",
    ):
        resp = public_client.get(path)
        assert resp.status_code == 200, path


def test_cron_watch_endpoint_is_protected(public_client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("CRON_SECRET", "test-cron-secret-value")
    monkeypatch.setattr(
        backend_main, "run_watch_cycle", lambda _fn, trigger="scheduled": [{"ok": True, "trigger": trigger}]
    )

    # Missing auth -> 401
    assert public_client.get("/api/cron/watch").status_code == 401
    # Wrong bearer token -> 401
    assert (
        public_client.get("/api/cron/watch", headers={"Authorization": "Bearer wrong"}).status_code
        == 401
    )
    # Valid bearer token -> 200
    ok = public_client.get(
        "/api/cron/watch", headers={"Authorization": "Bearer test-cron-secret-value"}
    )
    assert ok.status_code == 200
    assert ok.json()["trigger"] == "cron"
    assert ok.json()["checked"] == 1
