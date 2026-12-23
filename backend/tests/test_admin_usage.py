"""GET /v1/admin/usage: admin only, tokens and estimated cost per day and provider, from every model call."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin import create_token
from app.api.admin import Price, cost, prices_from
from app.db import ModelUsage, utcnow
from app.pipeline.build import execute_build
from tests.conftest import make_settings
from tests.pipeline_support import Harness, harness

pytestmark = pytest.mark.anyio


@pytest.fixture
async def h(sessionmaker: async_sessionmaker[AsyncSession]) -> AsyncIterator[Harness]:
    async for value in harness(make_settings(mock_mode=True), sessionmaker):
        yield value


async def admin_headers(h: Harness, name: str = "admin") -> dict[str, str]:
    token = await create_token(h.sessionmaker, h.settings, name, admin=True)
    return {"Authorization": f"Bearer {token}"}


async def test_usage_needs_an_admin_token(h: Harness) -> None:
    response = await h.client.get("/v1/admin/usage", headers=h.auth)
    assert response.status_code == 403
    assert (await h.client.get("/v1/admin/usage")).status_code == 401


async def test_usage_adds_up_tokens_and_cost_per_day_and_provider(h: Harness) -> None:
    now = utcnow()
    async with h.sessionmaker() as session:
        session.add_all(
            [
                ModelUsage(
                    provider="anthropic",
                    model="claude-sonnet-5-5",
                    input_tokens=1_000_000,
                    output_tokens=100_000,
                    web_search_requests=10,
                    created_at=now,
                ),
                ModelUsage(
                    provider="anthropic",
                    model="claude-haiku-5-5",
                    input_tokens=2_000_000,
                    cache_read_tokens=1_000_000,
                    created_at=now,
                ),
                ModelUsage(
                    provider="anthropic",
                    model="claude-sonnet-5-5",
                    output_tokens=1_000_000,
                    created_at=now - timedelta(days=1),
                ),
                ModelUsage(
                    provider="anthropic",
                    model="claude-sonnet-5-5",
                    output_tokens=1_000_000,
                    created_at=now - timedelta(days=40),
                ),  # outside the 30 days
            ]
        )
        await session.commit()
    response = await h.client.get("/v1/admin/usage", headers=await admin_headers(h))
    assert response.status_code == 200
    report = response.json()
    today, yesterday = report["days"]
    assert today["provider"] == "anthropic" and today["calls"] == 2
    assert today["inputTokens"] == 3_000_000 and today["webSearches"] == 10
    # Sonnet: $2 in + $1 out + $0.10 search; Haiku: $0.20 in + $0.01 cache reads.
    assert today["estimatedCostUsd"] == pytest.approx(3.31)
    assert yesterday["estimatedCostUsd"] == pytest.approx(10.0)
    assert report["totalEstimatedCostUsd"] == pytest.approx(13.31)
    short = (await h.client.get("/v1/admin/usage?days=1", headers=await admin_headers(h, "admin-2"))).json()
    assert [d["date"] for d in short["days"]] == [today["date"]]


async def test_builds_and_intake_calls_are_recorded(h: Harness) -> None:
    job_id = await h.start()
    await execute_build(h.services, job_id, 1)
    turn = await h.client.post(
        "/v1/intake/turn", json={"messages": [{"role": "user", "text": "Film photography"}]}, headers=h.auth
    )
    assert turn.status_code == 200, turn.text
    report = (await h.client.get("/v1/admin/usage", headers=await admin_headers(h))).json()
    (day,) = report["days"]
    pipeline_calls = len(h.provider.calls)
    assert day["provider"] == "fake" and day["calls"] == pipeline_calls + 1
    assert day["estimatedCostUsd"] == 0  # the FakeProvider's models have no price


def test_prices_come_from_providers_yaml() -> None:
    models, searches = prices_from(
        {
            "anthropic": {"prices": {"m": {"input": 1, "output": 2}}, "web_search_per_1000": 10},
            "fallback_chain": [],
        }
    )
    assert models == {"m": Price(input=1, output=2)} and searches == {"anthropic": 10.0}
    row = ModelUsage(
        provider="anthropic",
        model="unknown",
        input_tokens=5,
        output_tokens=5,
        cache_read_tokens=0,
        cache_write_tokens=0,
        web_search_requests=0,
    )
    assert cost(row, models, searches) == 0
