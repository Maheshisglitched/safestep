"""Focused Phase 4 pytest tests: service worker, manifest, and offline safety rules."""

from __future__ import annotations

import re

from backend import main
from fastapi.testclient import TestClient


def test_service_worker_and_manifest_served_with_safe_rules() -> None:
    client = TestClient(main.app)

    sw = client.get("/sw.js")
    assert sw.status_code == 200
    assert sw.headers.get("service-worker-allowed") == "/"
    assert sw.headers.get("cache-control") == "no-cache"

    body = sw.text
    # Versioned cache & cleanup of old versions
    assert 'CACHE_VERSION = "safestep-shell-v17"' in body
    assert "caches.delete" in body
    # Never cache coordinator or API responses
    assert '"/api/"' in body
    assert '"/coordinator"' in body
    assert '"coordinator.js"' in body

    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.json()["short_name"] == "SafeStep"


def test_citizen_page_registers_sw_and_keeps_call_112() -> None:
    client = TestClient(main.app)
    html = client.get("/").text
    assert 'href="/manifest.webmanifest"' in html
    assert 'href="tel:112"' in html
    assert 'id="offlineBanner"' in html


def test_offline_shell_includes_local_citizen_assets_only(public_client: TestClient) -> None:
    sw = public_client.get("/sw.js").text
    shell = re.search(r"const APP_SHELL\s*=\s*\[(.*?)\]", sw, re.DOTALL)
    assert shell, "Missing citizen cache manifest"
    urls = set(re.findall(r'"([^"]+)"', shell[1]))
    html = public_client.get("/").text
    dependencies = set(re.findall(r'(?:href|src)="(/static/[^"]+)"', html))
    assert dependencies | {"/", "/manifest.webmanifest"} <= urls
    for url in urls:
        assert url in {"/", "/manifest.webmanifest"} or url.startswith("/static/")
        assert "coordinator" not in url and "volunteer" not in url
        response = public_client.get(url)
        assert response.status_code == 200, url
        assert response.content, url
