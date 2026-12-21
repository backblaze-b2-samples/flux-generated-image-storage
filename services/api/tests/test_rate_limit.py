"""Tests for per-IP fixed-window rate limiting."""

import json
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import settings
from main import app


@pytest.mark.asyncio
async def test_read_requests_are_rate_limited(client, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_minute", 3)

    # /health is a read-tier GET; the 4th within the window is rejected.
    statuses = [(await client.get("/health")).status_code for _ in range(4)]
    assert statuses == [200, 200, 200, 429]


@pytest.mark.asyncio
async def test_forwarded_header_cannot_refresh_transport_peers_budget(monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_minute", 2)

    transport = ASGITransport(app=app, client=("127.0.0.1", 54321))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        statuses = [
            (
                await client.get("/health", headers={"X-Forwarded-For": f"198.51.100.{hop}"})
            ).status_code
            for hop in (1, 2, 3)
        ]

    assert statuses == [200, 200, 429]


@pytest.mark.asyncio
async def test_distinct_transport_peers_have_distinct_budgets(monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_minute", 1)

    statuses = []
    for peer in ("127.0.0.1", "127.0.0.2"):
        transport = ASGITransport(app=app, client=(peer, 54321))
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health", headers={"X-Forwarded-For": "198.51.100.9"})
            statuses.append(response.status_code)

    assert statuses == [200, 200]


def test_supported_api_launch_disables_proxy_headers():
    root = Path(__file__).resolve().parents[3]
    scripts = json.loads((root / "package.json").read_text())["scripts"]

    assert "--no-proxy-headers" in scripts["dev:api"].split()


@pytest.mark.asyncio
async def test_rate_limited_response_shape(client, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_minute", 1)

    await client.get("/health")
    resp = await client.get("/health")

    assert resp.status_code == 429
    assert "Retry-After" in resp.headers
    assert resp.json()["detail"]


@pytest.mark.asyncio
async def test_write_tier_has_separate_budget(client, monkeypatch):
    # Reads exhausted, but a DELETE draws from the (separate) write budget.
    from app.service import files as files_service

    monkeypatch.setattr(settings, "rate_limit_per_minute", 1)
    monkeypatch.setattr(settings, "rate_limit_write_per_minute", 5)
    monkeypatch.setattr(files_service, "delete_file", lambda key: None)

    await client.get("/health")
    assert (await client.get("/health")).status_code == 429  # read budget spent

    # Delete uses the (still-unspent) write tier, so it is not throttled.
    resp = await client.delete("/files-by-key", params={"key": "flux/x.txt"})
    assert resp.status_code == 200
