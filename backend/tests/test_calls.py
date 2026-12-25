"""Saved calls of an unfinished stage: the key, and the database store."""

from __future__ import annotations

import uuid
from dataclasses import replace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db import Job, utcnow
from app.pipeline.calls import JobCallStore, MemoryCallStore, call_key
from app.providers.base import CompletionRequest, Message

pytestmark = pytest.mark.anyio


def request(text: str = "Write lesson m1-l1") -> CompletionRequest:
    return CompletionRequest(
        role="writer",
        system="You write lessons.",
        messages=[Message.user(text)],
        prompt_name="lesson_writer",
        prompt_version="4",
        stage="write_module",
    )


def test_the_key_changes_with_anything_that_changes_the_reply() -> None:
    key = call_key(request(), "anthropic", "claude-sonnet-5-5")
    assert key == call_key(request(), "anthropic", "claude-sonnet-5-5")
    others = [
        call_key(request("Write lesson m1-l1 with these notes"), "anthropic", "claude-sonnet-5-5"),
        call_key(request(), "anthropic", "claude-opus-5-5"),
        call_key(replace(request(), round=2), "anthropic", "claude-sonnet-5-5"),
        call_key(replace(request(), prompt_version="5"), "anthropic", "claude-sonnet-5-5"),
        call_key(replace(request(), system="Other rules."), "anthropic", "claude-sonnet-5-5"),
    ]
    assert len({key, *others}) == 6


async def test_memory_store_clears_one_stage() -> None:
    store = MemoryCallStore()
    await store.put("write_module", "a", {"output": 1})
    await store.put("critic", "b", {"output": 2})
    await store.clear("write_module")
    assert await store.get("write_module", "a") is None and await store.get("critic", "b") == {"output": 2}


async def test_job_store_saves_reads_and_clears_a_stage(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with sessionmaker() as session:
        session.add(
            Job(
                id="j_1",
                token_id=uuid.uuid4(),
                kind="build",
                status="running",
                input={},
                stage_outputs={},
                stages=[],
                expires_at=utcnow(),
            )
        )
        await session.commit()
    store = JobCallStore(sessionmaker, "j_1")
    await store.put("write_module", "k1", {"output": {"x": 1}})
    await store.put("write_module", "k1", {"output": {"x": 2}})  # the same key again replaces it
    await store.put("critic", "k2", {"output": {"y": 1}})
    assert await store.get("write_module", "k1") == {"output": {"x": 2}}
    assert await store.get("critic", "k1") is None  # another stage's key doesn't match
    await store.clear("write_module")
    assert await store.get("write_module", "k1") is None
    assert await store.get("critic", "k2") == {"output": {"y": 1}}
