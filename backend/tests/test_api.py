from __future__ import annotations

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin import revoke_token
from app.main import create_app
from tests.conftest import make_settings

pytestmark = pytest.mark.anyio

PROBLEM = "application/problem+json"


async def test_health_needs_no_auth(client: httpx.AsyncClient) -> None:
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer pm_wrong"}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer "}],
)
async def test_providers_rejects_missing_or_wrong_token(
    client: httpx.AsyncClient, headers: dict[str, str]
) -> None:
    r = await client.get("/v1/providers", headers=headers)
    assert r.status_code == 401
    assert r.headers["content-type"] == PROBLEM
    assert r.headers["www-authenticate"] == "Bearer"
    body = r.json()
    assert body["type"] == "unauthorized"
    assert body["status"] == 401
    assert "pm_" not in r.text


async def test_providers_lists_claude_with_roles_and_capabilities(
    client: httpx.AsyncClient, auth: dict[str, str]
) -> None:
    r = await client.get("/v1/providers", headers=auth)
    assert r.status_code == 200
    assert r.json() == [
        {
            "name": "anthropic",
            "displayName": "Claude",
            "isDefault": True,
            "models": {
                "planner": "claude-sonnet-5-5",
                "writer": "claude-sonnet-5-5",
                "fast": "claude-haiku-5-5",
                "vision": "claude-sonnet-5-5",
            },
            "capabilities": {
                "vision": True,
                "webSearch": True,
                "jsonSchema": True,
                "tools": True,
                "streaming": True,
                "maxContext": 200000,
            },
        }
    ]


async def test_provider_without_key_is_not_listed(
    sessionmaker: async_sessionmaker[AsyncSession], auth: dict[str, str]
) -> None:
    app = create_app(make_settings(anthropic_api_key=""), sessionmaker)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        r = await c.get("/v1/providers", headers=auth)
    assert r.status_code == 200
    assert r.json() == []


async def test_revoked_token_is_rejected(
    client: httpx.AsyncClient, auth: dict[str, str], sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    assert (await client.get("/v1/providers", headers=auth)).status_code == 200
    await revoke_token(sessionmaker, "iphone")
    r = await client.get("/v1/providers", headers=auth)
    assert r.status_code == 401
    assert r.json()["type"] == "unauthorized"


@pytest.mark.parametrize(("version", "status"), [("0.9.9", 426), ("1", 200), ("1.0.0", 200), ("2.3", 200)])
async def test_client_version_gate(
    client: httpx.AsyncClient, auth: dict[str, str], version: str, status: int
) -> None:
    r = await client.get("/v1/providers", headers={**auth, "X-Client-Version": version})
    assert r.status_code == status
    if status == 426:
        assert r.headers["content-type"] == PROBLEM
        assert r.json()["type"] == "client_outdated"
        assert "1.0.0" in r.json()["detail"]


async def test_outdated_client_is_rejected_before_auth(client: httpx.AsyncClient) -> None:
    # An outdated app should be told to update, not to reconnect.
    r = await client.get("/v1/providers", headers={"X-Client-Version": "0.1"})
    assert r.status_code == 426


async def test_malformed_client_version(client: httpx.AsyncClient, auth: dict[str, str]) -> None:
    r = await client.get("/v1/providers", headers={**auth, "X-Client-Version": "banana"})
    assert r.status_code == 400
    assert r.json()["type"] == "invalid_request"


async def test_health_ignores_client_version(client: httpx.AsyncClient) -> None:
    assert (await client.get("/health", headers={"X-Client-Version": "0.0.1"})).status_code == 200


async def test_unknown_route_is_problem_json(client: httpx.AsyncClient) -> None:
    r = await client.get("/v1/nope")
    assert r.status_code == 404
    assert r.headers["content-type"] == PROBLEM
    assert r.json() == {"type": "not_found", "title": "Not found", "status": 404}
