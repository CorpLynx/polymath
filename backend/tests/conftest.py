"""Test fixtures: an in-memory SQLite database and an httpx client against the ASGI app. No network."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx
import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.admin import create_token
from app.config import Settings
from app.db import Base, make_sessionmaker
from app.main import create_app

SECRET = "test-secret-" + "x" * 32


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def no_network_for_the_anthropic_sdk(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Anthropic SDK uses httpx2, which respx doesn't patch: fail any real request instead of sending it."""

    async def refuse(*_: Any, **__: Any) -> Any:
        raise RuntimeError("network access in tests: mock the Messages API (tests/httpx2_respx.py)")

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", refuse)


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "token_hash_secret": SECRET,
        "database_url": "sqlite+aiosqlite://",
        "anthropic_api_key": "sk-ant-test",
        "min_client_version": "1.0.0",
        **overrides,
    }
    return Settings(_env_file=None, **values)


@pytest.fixture
async def sessionmaker() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield make_sessionmaker(engine)
    await engine.dispose()


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
async def client(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings, sessionmaker)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
async def token(settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]) -> str:
    return await create_token(sessionmaker, settings, "iphone")


@pytest.fixture
def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
