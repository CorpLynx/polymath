"""Putting builds on the arq queue.

There's one queue and one worker. A mock build (created by api-mock, `jobs.mock`) runs in the same worker with
the FakeProvider and fixed sources, so it never needs a key or the network.

Every build is enqueued with the arq job id `build:<job id>:<run>`, so arq refuses a second copy of the same
run while one is queued, and a retry (a new run) can be enqueued after the first finished.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Protocol

from arq.connections import RedisSettings, create_pool

log = logging.getLogger("polymath.queue")

BUILD_TASK = "run_build"


def arq_job_id(job_id: str, run: int) -> str:
    return f"build:{job_id}:{run}"


class JobQueue(Protocol):
    async def enqueue_build(self, job_id: str, run: int) -> bool:
        """Queue a run of the build. True once it's on the queue (also when that run already was), False if
        the queue can't be reached."""
        ...


async def _enqueue(pool: Any, job_id: str, run: int) -> bool:
    try:
        # arq returns None when a job with this id already exists: that run is queued or running already.
        await pool.enqueue_job(BUILD_TASK, job_id, run, _job_id=arq_job_id(job_id, run))
    except Exception as exc:
        # The job stays queued in the database; the worker's dispatch cron enqueues it once Redis is back.
        log.warning("enqueue failed", extra={"job_id": job_id, "error": type(exc).__name__})
        return False
    return True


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

    async def enqueue_build(self, job_id: str, run: int) -> bool:
        try:
            pool = await self.redis()
        except Exception as exc:
            log.warning("queue unavailable", extra={"job_id": job_id, "error": type(exc).__name__})
            return False
        return await _enqueue(pool, job_id, run)

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.aclose()
            self._pool = None


class PoolQueue:
    """Enqueues through an existing arq pool (the worker's own `ctx["redis"]`)."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def enqueue_build(self, job_id: str, run: int) -> bool:
        return await _enqueue(self._pool, job_id, run)


class MemoryQueue:
    """Records what would be enqueued (tests and the eval harness)."""

    def __init__(self) -> None:
        self.enqueued: list[tuple[str, int]] = []

    async def enqueue_build(self, job_id: str, run: int) -> bool:
        if (job_id, run) not in self.enqueued:
            self.enqueued.append((job_id, run))
        return True
