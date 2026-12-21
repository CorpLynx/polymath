from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin import AdminError, connect_url, create_token, list_tokens, revoke_token
from app.config import Settings
from app.db import ApiToken
from app.errors import ProblemError
from app.providers.registry import ProviderRegistry
from app.security import TOKEN_PREFIX, hash_token
from app.versioning import is_outdated, parse_version
from tests.conftest import SECRET, make_settings

pytestmark = pytest.mark.anyio


async def test_token_is_stored_only_as_hmac(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    token = await create_token(sessionmaker, settings, "iphone")
    assert token.startswith(TOKEN_PREFIX) and len(token) > 40
    async with sessionmaker() as s:
        row = (await s.scalars(select(ApiToken))).one()
    assert row.token_hash == hash_token(token, SECRET)
    assert token not in row.token_hash


async def test_duplicate_name_is_rejected(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await create_token(sessionmaker, settings, "iphone")
    with pytest.raises(AdminError, match="already exists"):
        await create_token(sessionmaker, settings, "iphone")


async def test_revoke_frees_the_name_and_keeps_history(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await create_token(sessionmaker, settings, "iphone")
    await revoke_token(sessionmaker, "iphone")
    await create_token(sessionmaker, settings, "iphone")
    rows = await list_tokens(sessionmaker)
    assert len(rows) == 2
    assert sum(r.revoked_at is not None for r in rows) == 1
    with pytest.raises(AdminError, match="no token"):
        await revoke_token(sessionmaker, "ipad")


def test_connect_url_round_trips() -> None:
    url = connect_url("https://polymath.example.ts.net/", "pm_abc+/=")
    parsed = urlparse(url)
    assert (parsed.scheme, parsed.netloc) == ("polymath", "connect")
    assert parse_qs(parsed.query) == {"server": ["https://polymath.example.ts.net"], "token": ["pm_abc+/="]}


def test_token_hash_secret_is_required_and_long() -> None:
    with pytest.raises(ValidationError):
        make_settings(token_hash_secret="")
    with pytest.raises(ValidationError):
        make_settings(token_hash_secret="short")


@pytest.mark.parametrize(
    ("value", "parsed"),
    [("1", (1, 0, 0)), ("1.2", (1, 2, 0)), ("1.2.3", (1, 2, 3)), (" 10.0.1 ", (10, 0, 1))],
)
def test_parse_version(value: str, parsed: tuple[int, int, int]) -> None:
    assert parse_version(value) == parsed


@pytest.mark.parametrize("value", ["", "v1", "1.2.3.4", "1.x", "1..2"])
def test_parse_version_rejects(value: str) -> None:
    with pytest.raises(ValueError):
        parse_version(value)


def test_version_ordering_is_numeric() -> None:
    assert is_outdated("1.9.0", "1.10.0")
    assert not is_outdated("1.10.0", "1.9.0")


def test_registry_resolves_preferred_then_default() -> None:
    reg = ProviderRegistry.from_settings(make_settings())
    assert reg.names() == ["anthropic"]
    assert reg.resolve("gemini") is reg.resolve(None)
    empty = ProviderRegistry.from_settings(make_settings(anthropic_api_key=None))
    assert empty.resolve("anthropic") is None


def test_registry_rejects_missing_role(tmp_path: Path) -> None:
    cfg = tmp_path / "providers.yaml"
    cfg.write_text("anthropic:\n  models: {planner: a, writer: b, fast: c}\n")
    with pytest.raises(ValueError, match="vision"):
        ProviderRegistry.from_settings(make_settings(providers_config=cfg))


def test_unknown_problem_type_is_a_bug() -> None:
    with pytest.raises(ValueError):
        ProblemError("teapot", 418)
