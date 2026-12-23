"""Caches for source API responses, and the cached HTTP fetch every adapter uses.

`PostgresCache` keeps responses in the `source_cache` table so quotas (YouTube's daily units above all) last;
`MemoryCache` is for tests and one-off tools. Values must be JSON-serializable. `fetch_cached` never raises:
timeouts, HTTP errors and malformed bodies are logged as warnings and return None, and None is never cached.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime, timedelta
from typing import Any, Literal

import httpx
from sqlalchemy import JSON, DateTime, Text, delete, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, utcnow
from app.sources.base import Cache, SourceCandidate

log = logging.getLogger("polymath.sources")

REQUEST_TIMEOUT = 10.0  # seconds, per request
USER_AGENT = "Polymath/0.1 (course builder; +https://github.com/CorpLynx/polymath)"


class SourceCacheEntry(Base):
    """One cached API response. Rows past `expires_at` are ignored and removed by `purge_expired`."""

    __tablename__ = "source_cache"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[Any] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class PostgresCache:
    """`Cache` backed by the `source_cache` table (SQLite works too, for tests)."""

    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    async def get(self, key: str) -> Any | None:
        query = select(SourceCacheEntry.value).where(
            SourceCacheEntry.key == key, SourceCacheEntry.expires_at > utcnow()
        )
        async with self._sessionmaker() as session:
            return (await session.execute(query)).scalar_one_or_none()

    async def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        row = {"key": key, "value": value, "expires_at": utcnow() + timedelta(seconds=ttl_seconds)}
        update = {"value": row["value"], "expires_at": row["expires_at"]}
        async with self._sessionmaker() as session:
            if session.get_bind().dialect.name == "postgresql":
                pg = pg_insert(SourceCacheEntry).values(**row)
                await session.execute(pg.on_conflict_do_update(index_elements=["key"], set_=update))
            else:
                lite = sqlite_insert(SourceCacheEntry).values(**row)
                await session.execute(lite.on_conflict_do_update(index_elements=["key"], set_=update))
            await session.commit()

    async def purge_expired(self) -> int:
        """Delete expired rows; returns how many were removed."""
        async with self._sessionmaker() as session:
            result = await session.execute(
                delete(SourceCacheEntry).where(SourceCacheEntry.expires_at <= utcnow())
            )
            await session.commit()
            return int(getattr(result, "rowcount", 0) or 0)


class MemoryCache:
    """In-process `Cache`. Values go through JSON as in Postgres, so tests catch values it can't store."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._entries: dict[str, tuple[float, str]] = {}

    async def get(self, key: str) -> Any | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        expires, raw = entry
        if self._clock() >= expires:
            del self._entries[key]
            return None
        return json.loads(raw)

    async def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        self._entries[key] = (self._clock() + ttl_seconds, json.dumps(value))


def cache_key(adapter: str, url: str, params: Mapping[str, Any] | None = None) -> str:
    """`<adapter>:<hash of url and params>`. Secrets (API keys) must not be part of `params`."""
    raw = json.dumps([url, sorted((params or {}).items())], default=str, ensure_ascii=False)
    return f"{adapter}:{hashlib.sha256(raw.encode()).hexdigest()[:40]}"


async def cached(
    cache: Cache, key: str, ttl_seconds: int, produce: Callable[[], Awaitable[Any | None]]
) -> Any | None:
    """Return the cached value for `key`, or produce, store and return it. A broken cache is only logged."""
    try:
        hit = await cache.get(key)
    except Exception as exc:
        log.warning("source cache read failed", extra={"key": key, "error": type(exc).__name__})
        hit = None
    if hit is not None:
        return hit
    value = await produce()
    if value is not None:
        try:
            await cache.set(key, value, ttl_seconds)
        except Exception as exc:
            log.warning("source cache write failed", extra={"key": key, "error": type(exc).__name__})
    return value


def _public_url(url: str) -> str:
    """The URL without its query string, which may carry an API key; safe to log."""
    try:
        return str(httpx.URL(url).copy_with(query=None))
    except Exception:
        return "<invalid url>"


async def fetch(
    http: httpx.AsyncClient,
    url: str,
    *,
    adapter: str,
    params: Mapping[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
    json_body: Any | None = None,
    parse: Literal["json", "text"] = "json",
) -> Any | None:
    """GET (or POST when `json_body` is given) and parse; None after logging a warning on any failure."""
    request_headers = dict(headers or {})
    if "python-httpx" in http.headers.get("user-agent", "python-httpx"):
        request_headers.setdefault("User-Agent", USER_AGENT)
    try:
        response = await http.request(
            "POST" if json_body is not None else "GET",
            url,
            params=dict(params) if params else None,
            headers=request_headers,
            json=json_body,
            timeout=REQUEST_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        log.warning(
            "source request failed",
            extra={"adapter": adapter, "url": _public_url(url), "error": type(exc).__name__},
        )
        return None
    if response.status_code != 200:
        log.warning(
            "source request failed",
            extra={"adapter": adapter, "url": _public_url(url), "status": response.status_code},
        )
        return None
    if parse == "text":
        return response.text
    try:
        return response.json()
    except ValueError:
        log.warning("source response is not JSON", extra={"adapter": adapter, "url": _public_url(url)})
        return None


async def fetch_cached(
    http: httpx.AsyncClient,
    cache: Cache,
    url: str,
    *,
    adapter: str,
    ttl_seconds: int,
    params: Mapping[str, Any] | None = None,
    secret_params: Mapping[str, str] | None = None,
    headers: Mapping[str, str] | None = None,
    json_body: Any | None = None,
    parse: Literal["json", "text"] = "json",
    reduce: Callable[[Any], Any] | None = None,
) -> Any | None:
    """`fetch` through the cache. `reduce` parses or trims a response before it is stored; if it raises, the
    response counts as malformed. `secret_params` are sent but kept out of the cache key."""
    key_params: dict[str, Any] = dict(params or {})
    if json_body is not None:
        key_params["__body__"] = json_body

    async def produce() -> Any | None:
        data = await fetch(
            http,
            url,
            adapter=adapter,
            params={**(params or {}), **(secret_params or {})},
            headers=headers,
            json_body=json_body,
            parse=parse,
        )
        if data is None or reduce is None:
            return data
        try:
            return reduce(data)
        except (
            Exception
        ) as exc:  # KeyError, TypeError, XML ParseError...: the body isn't what the API documents
            log.warning(
                "source response has an unexpected shape",
                extra={"adapter": adapter, "url": _public_url(url), "error": type(exc).__name__},
            )
            return None

    return await cached(cache, cache_key(adapter, url, key_params), ttl_seconds, produce)


async def guarded(adapter: str, work: Awaitable[list[SourceCandidate]]) -> list[SourceCandidate]:
    """Run an adapter's search so that any failure (including a response of an unexpected shape) yields []."""
    try:
        return await work
    except Exception:
        log.warning("source adapter failed", extra={"adapter": adapter}, exc_info=True)
        return []
