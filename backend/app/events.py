"""Live notification of new job events, so SSE streams wake up as soon as the worker writes one.

The events themselves live in `job_events`; the bus only says "job X has event N now". `RedisEventBus` uses
Redis (Valkey) pub/sub between the worker and the API processes, `MemoryEventBus` works inside one process
(tests, the eval harness). A subscriber that misses a message loses nothing: SSE streams also re-read
`job_events` every few seconds, and a bus that fails falls back to that polling.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any, Protocol

log = logging.getLogger("polymath.events")

CHANNEL_PREFIX = "polymath:job-events:"


def channel(job_id: str) -> str:
    return CHANNEL_PREFIX + job_id


class Subscription(Protocol):
    async def wait(self, timeout: float) -> bool:
        """Wait until the job has a new event (True) or `timeout` seconds pass (False)."""
        ...


class EventBus(Protocol):
    async def publish(self, job_id: str, seq: int) -> None: ...

    def subscribe(self, job_id: str) -> Any:
        """An async context manager yielding a `Subscription`."""
        ...


class _Sleeper:
    """A subscription that never hears anything: the stream polls on its timeout."""

    async def wait(self, timeout: float) -> bool:
        await asyncio.sleep(timeout)
        return False


class MemoryEventBus:
    def __init__(self) -> None:
        self._waiters: dict[str, set[asyncio.Event]] = {}

    async def publish(self, job_id: str, seq: int) -> None:
        for event in self._waiters.get(job_id, set()):
            event.set()

    @asynccontextmanager
    async def subscribe(self, job_id: str) -> AsyncIterator[Subscription]:
        event = asyncio.Event()
        self._waiters.setdefault(job_id, set()).add(event)
        try:
            yield _MemorySubscription(event)
        finally:
            waiters = self._waiters.get(job_id, set())
            waiters.discard(event)
            if not waiters:
                self._waiters.pop(job_id, None)


class _MemorySubscription:
    def __init__(self, event: asyncio.Event) -> None:
        self._event = event

    async def wait(self, timeout: float) -> bool:
        try:
            await asyncio.wait_for(self._event.wait(), timeout)
        except TimeoutError:
            return False
        self._event.clear()
        return True


class RedisEventBus:
    """Pub/sub on `polymath:job-events:<job id>`. `connect` returns a redis.asyncio client (the arq pool works:
    ArqRedis is one); errors are logged and never reach the caller."""

    def __init__(self, connect: Callable[[], Awaitable[Any]]) -> None:
        self._connect = connect

    async def publish(self, job_id: str, seq: int) -> None:
        try:
            redis = await self._connect()
            await redis.publish(channel(job_id), str(seq))
        except Exception as exc:
            log.warning("event publish failed", extra={"job_id": job_id, "error": type(exc).__name__})

    @asynccontextmanager
    async def subscribe(self, job_id: str) -> AsyncIterator[Subscription]:
        pubsub = None
        try:
            redis = await self._connect()
            pubsub = redis.pubsub()
            await pubsub.subscribe(channel(job_id))
        except Exception as exc:
            log.warning("event subscribe failed", extra={"job_id": job_id, "error": type(exc).__name__})
            pubsub = None
        try:
            yield _RedisSubscription(pubsub) if pubsub is not None else _Sleeper()
        finally:
            if pubsub is not None:
                try:
                    await pubsub.unsubscribe()
                    await pubsub.aclose()
                except Exception:
                    log.debug("event unsubscribe failed", exc_info=True)


class _RedisSubscription:
    def __init__(self, pubsub: Any) -> None:
        self._pubsub = pubsub
        self._broken = False

    async def wait(self, timeout: float) -> bool:
        if self._broken:
            await asyncio.sleep(timeout)
            return False
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        try:
            while (left := deadline - loop.time()) > 0:
                message = await self._pubsub.get_message(ignore_subscribe_messages=True, timeout=left)
                if message is not None and message.get("type") == "message":
                    return True
        except Exception as exc:
            log.warning("event subscription failed; polling instead", extra={"error": type(exc).__name__})
            self._broken = True
            await asyncio.sleep(max(deadline - loop.time(), 0))
        return False
