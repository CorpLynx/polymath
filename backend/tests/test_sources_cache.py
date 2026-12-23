"""Source caches: MemoryCache TTL, PostgresCache on SQLite, and the cached fetch helper."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.sources.cache import MemoryCache, PostgresCache, SourceCacheEntry, cache_key, cached, fetch_cached

pytestmark = pytest.mark.anyio


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def test_memory_cache_expires_after_its_ttl() -> None:
    clock = Clock()
    cache = MemoryCache(clock=clock)
    await cache.set("k", {"a": [1, 2]}, ttl_seconds=10)
    clock.now += 9.9
    assert await cache.get("k") == {"a": [1, 2]}
    clock.now += 0.1
    assert await cache.get("k") is None
    assert await cache.get("missing") is None


async def test_memory_cache_stores_json_like_postgres() -> None:
    cache = MemoryCache()
    await cache.set("k", {"t": (1, 2)}, ttl_seconds=60)
    assert await cache.get("k") == {"t": [1, 2]}
    stored = await cache.get("k")
    assert stored is not None
    stored["t"].append(3)  # callers can't change what's cached
    assert await cache.get("k") == {"t": [1, 2]}
    with pytest.raises(TypeError):
        await cache.set("bad", {1, 2}, ttl_seconds=60)


async def test_postgres_cache_round_trip_upsert_and_expiry(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    cache = PostgresCache(sessionmaker)
    assert await cache.get("k") is None
    await cache.set("k", [{"title": "Chemistry 2e"}], ttl_seconds=3600)
    assert await cache.get("k") == [{"title": "Chemistry 2e"}]
    await cache.set("k", "replaced", ttl_seconds=3600)
    assert await cache.get("k") == "replaced"

    await cache.set("old", {"x": 1}, ttl_seconds=-1)
    assert await cache.get("old") is None
    assert await cache.purge_expired() == 1
    async with sessionmaker() as session:
        keys = (await session.scalars(select(SourceCacheEntry.key))).all()
    assert keys == ["k"]


class BrokenCache:
    async def get(self, key: str) -> Any | None:
        raise RuntimeError("database is down")

    async def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        raise RuntimeError("database is down")


async def test_a_broken_cache_does_not_stop_searches() -> None:
    async def produce() -> Any | None:
        return {"ok": True}

    assert await cached(BrokenCache(), "k", 60, produce) == {"ok": True}


async def test_nothing_is_cached_when_producing_fails() -> None:
    cache = MemoryCache()
    calls = 0

    async def produce() -> Any | None:
        nonlocal calls
        calls += 1
        return None

    assert await cached(cache, "k", 60, produce) is None
    assert await cached(cache, "k", 60, produce) is None
    assert calls == 2


def test_cache_keys_are_stable_and_distinct() -> None:
    a = cache_key("openlibrary", "https://openlibrary.org/search.json", {"q": "latin", "limit": 5})
    assert a == cache_key("openlibrary", "https://openlibrary.org/search.json", {"limit": 5, "q": "latin"})
    assert a != cache_key("openlibrary", "https://openlibrary.org/search.json", {"q": "greek", "limit": 5})
    assert a.startswith("openlibrary:")


async def test_fetch_cached_keeps_secrets_out_of_the_key(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get("https://api.example.org/search").respond(json={"items": [1]})
    cache = MemoryCache()
    async with httpx.AsyncClient() as http:
        for key in ("first-secret", "rotated-secret"):
            data = await fetch_cached(
                http,
                cache,
                "https://api.example.org/search",
                adapter="test",
                ttl_seconds=60,
                params={"q": "x"},
                secret_params={"key": key},
            )
            assert data == {"items": [1]}
    assert route.call_count == 1  # a rotated key reuses the cached response
    assert route.calls.last.request.url.params["key"] == "first-secret"
    assert route.calls.last.request.headers["user-agent"].startswith("Polymath/")
    assert list(cache._entries) == [cache_key("test", "https://api.example.org/search", {"q": "x"})]
