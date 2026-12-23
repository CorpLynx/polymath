"""arq worker entry: `arq app.worker.WorkerSettings`.

`run_build(job_id, run)` runs one build (`app.pipeline.build`). Two crons keep things moving: every minute the
dispatcher hands waiting builds to the queue (after Redis was down, or when a hand-off went stale), and every
night the purge deletes expired jobs and source-cache entries.
"""

from __future__ import annotations

import logging
from typing import Any, ClassVar

import httpx
from arq import cron
from arq.connections import RedisSettings

from app import jobs
from app.config import get_settings
from app.db import make_engine, make_sessionmaker
from app.events import RedisEventBus
from app.logs import configure_logging
from app.pipeline.build import BuildServices, execute_build
from app.providers.registry import ProviderRegistry
from app.queue import PoolQueue
from app.sources import adapters_for
from app.sources.cache import PostgresCache

log = logging.getLogger("polymath.worker")

# A build should take under 10 minutes; this is the ceiling before arq gives up on a run.
BUILD_TIMEOUT = 45 * 60


async def ping(ctx: dict[str, Any]) -> str:
    return "pong"


async def run_build(ctx: dict[str, Any], job_id: str, run: int) -> str:
    outcome = await execute_build(ctx["services"], job_id, run)
    return outcome or "skipped"


async def dispatch_waiting(ctx: dict[str, Any]) -> int:
    services: BuildServices = ctx["services"]
    return len(await jobs.dispatch_all(services.sessionmaker, services.queue, services.settings))


async def purge(ctx: dict[str, Any]) -> None:
    services: BuildServices = ctx["services"]
    removed = await jobs.purge_expired(services.sessionmaker)
    cached = await PostgresCache(services.sessionmaker).purge_expired()
    log.info("purged", extra={"jobs": removed, "cache_entries": cached})


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = make_engine(settings.database_url)
    sessionmaker = make_sessionmaker(engine)
    redis = ctx["redis"]

    async def connect() -> Any:
        return redis

    ctx["engine"] = engine
    ctx["services"] = BuildServices(
        sessionmaker=sessionmaker,
        settings=settings,
        providers=ProviderRegistry.from_settings(settings),
        bus=RedisEventBus(connect),
        queue=PoolQueue(redis),
        http=httpx.AsyncClient(),
        cache=PostgresCache(sessionmaker),
        adapters=adapters_for(settings),
    )
    log.info("worker started")


async def shutdown(ctx: dict[str, Any]) -> None:
    services: BuildServices | None = ctx.get("services")
    if services is not None:
        await services.http.aclose()
    if (engine := ctx.get("engine")) is not None:
        await engine.dispose()


class WorkerSettings:
    functions: ClassVar[list[Any]] = [ping, run_build]
    cron_jobs: ClassVar[list[Any]] = [
        cron(dispatch_waiting, second={0}, run_at_startup=True),
        cron(purge, hour={4}, minute={15}),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    job_timeout = BUILD_TIMEOUT
    max_jobs = 10
    # A run that dies with the worker is run again (it resumes from the last saved stage).
    max_tries = 3
