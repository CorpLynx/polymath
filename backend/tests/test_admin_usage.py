"""GET /v1/admin/usage: admin only, tokens and estimated cost per day and provider, from every model call."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.admin import create_token
from app.api.admin import Price, cost, prices_from
from app.db import Job, ModelUsage, utcnow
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


async def test_a_jobs_calls_break_down_by_stage_prompt_and_critic_round(h: Harness) -> None:
    issue = {
        "itemId": "m1-l2-q1",
        "severity": "major",
        "kind": "quiz",
        "problem": "Two options are defensible.",
        "fix": "Make the distractor clearly wrong.",
    }
    h.provider.script["critic"] = [{"issues": [issue], "summary": "one problem"}]  # then no issues
    job_id = await h.start()
    assert await execute_build(h.services, job_id, 1) == "succeeded"
    headers = await admin_headers(h)
    response = await h.client.get(f"/v1/admin/usage?jobId={job_id}", headers=headers)
    assert response.status_code == 200, response.text
    job = response.json()["job"]
    assert job["jobId"] == job_id and job["total"]["calls"] == len(h.provider.calls)
    stages = [g["name"] for g in job["stages"]]
    assert stages == ["curriculum_map", "verify_rank", "outline", "write_module", "critic"]
    # Round 1 is the first review, the fact checks of three lessons and the gate, and the rewrite the review
    # caused; round 2 is the follow-up that found nothing (the fake rewrite is unchanged, so nothing is
    # fact-checked again).
    rounds = {g["name"]: g["calls"] for g in job["rounds"]}
    assert rounds == {"round 1": 6, "round 2": 1}
    async with h.sessionmaker() as session:
        saved = await session.get(Job, job_id)
        assert saved is not None
        stats = saved.stage_outputs["critic"]["output"]["roundStats"]
    assert stats[0] == {
        "round": 1,
        "scope": "full",
        "issues": 1,
        "blocking": 1,
        "resolved": 0,
        "factChecks": 4,
        "accuracyIssues": 0,
        "kinds": {"quiz": 1},
        "severities": {"major": 1},
        "targets": {"lesson": 1},
        "outlineRevised": False,
        "lessonsRewritten": 1,
        "gateRewritten": False,
    }
    assert stats[1]["scope"] == "changes" and stats[1]["issues"] == 0 and stats[1]["lessonsRewritten"] == 0
    missing = await h.client.get("/v1/admin/usage?jobId=j_missing", headers=headers)
    assert missing.status_code == 404 and missing.json()["type"] == "job_not_found"


async def test_usage_rows_record_the_reply_size_and_repairs(h: Harness) -> None:
    h.provider.script["gate_quiz"] = [{"questions": []}]  # invalid: the repair call uses the fixture
    job_id = await h.start()
    assert await execute_build(h.services, job_id, 1) == "succeeded"
    async with h.sessionmaker() as session:
        rows = list(await session.scalars(select(ModelUsage).where(ModelUsage.job_id == job_id)))
    assert all(r.reply_chars and r.reply_chars > 0 for r in rows)
    gate = [r for r in rows if r.prompt_name == "gate_quiz"]
    assert [r.attempt for r in gate] == ["first", "repair"]
    assert gate[1].problem_categories and all("m1" not in p for p in gate[1].problem_categories)
    assert {r.stage for r in gate} == {"write_module"} and {r.round for r in gate} == {0}
