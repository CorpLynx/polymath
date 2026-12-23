"""Putting builds on the arq queue.

Mock builds (created by api-mock, `MOCK_MODE=true`) go to their own queue, `arq:queue:mock`, which only the
`worker-mock` service reads. That worker runs with the FakeProvider and fixed sources, so a mock build never
needs a key or the network, and a real worker never picks one up. Each job row records which kind it is
(`jobs.mock`), so dispatching the next queued build and retries always target the right queue.

Every build is enqueued with the arq job id `build:<job id>`, so while one run of a build is queued or in
progress arq refuses a second (its results aren't kept, so a later retry can enqueue it again).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Protocol

from arq.connections import RedisSettings, create_pool
from arq.constants import default_queue_name

log = logging.getLogger("polymath.queue")

DEFAULT_QUEUE: str = default_queue_name
MOCK_QUEUE = f"{default_queue_name}:mock"
BUILD_TASK = "run_build"


def queue_name(mock: bool) -> str:
    return MOCK_QUEUE if mock else DEFAULT_QUEUE


def arq_job_id(job_id: str) -> str:
    return f"build:{job_id}"


class JobQueue(Protocol):
    async def enqueue_build(self, job_id: str, *, mock: bool) -> bool:
        """Queue a run of the build; False if one is already queued or running, or the queue is down."""
        ...


class ArqQueue:
    """Enqueues through a lazily created arq pool (nothing connects until the first build)."""

    def __init__(self, redis_url: str) -> None:
        self._settings = RedisSettings.from_dsn(redis_url)
        self._pool: Any = None
        self._lock = asyncio.Lock()

    async def redis(self) -> Any:
        """The arq pool (an ArqRedis, which is a redis.asyncio client), created on first use."""
        async with self._lock:
            if self._pool is None:
                self._pool = await create_pool(self._settings)
            return self._pool

    async def enqueue_build(self, job_id: str, *, mock: bool) -> bool:
        try:
            pool = await self.redis()
            job = await pool.enqueue_job(BUILD_TASK, job_id, _job_id=arq_job_id(job_id), _queue_name=queue_name(mock))
        except Exception as exc:
            # The job stays queued in the database; the worker's dispatch cron enqueues it once Redis is back.
            log.warning("enqueue failed", extra={"job_id": job_id, "error": type(exc).__name__})
            return False
        return job is not None

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.aclose()
            self._pool = None


class PoolQueue:
    """Enqueues through an existing arq pool (the worker's own `ctx["redis"]`)."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def enqueue_build(self, job_id: str, *, mock: bool) -> bool:
        try:
            job = await self._pool.enqueue_job(
                BUILD_TASK, job_id, _job_id=arq_job_id(job_id), _queue_name=queue_name(mock)
            )
        except Exception as exc:
            log.warning("enqueue failed", extra={"job_id": job_id, "error": type(exc).__name__})
            return False
        return job is not None


class MemoryQueue:
    """Records what would be enqueued (tests and the eval harness)."""

    def __init__(self) -> None:
        self.enqueued: list[tuple[str, bool]] = []

    async def enqueue_build(self, job_id: str, *, mock: bool) -> bool:
        self.enqueued.append((job_id, mock))
        return True
