"""One run of a build job: what the worker's `run_build` task does, and what tests and the eval harness call
directly.

A mock job (created by api-mock) runs with the FakeProvider and the fixed sources and fetches nothing. A real
job uses the provider the app asked for (else the default) followed by the fallback chain, wrapped so every
call is recorded for the usage report and counted against `MAX_BUILD_TOKENS`.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import jobs
from app.config import Settings
from app.db import Job
from app.events import EventBus
from app.pipeline.calls import JobCallStore
from app.pipeline.context import BuildContext, RecordingProvider
from app.pipeline.runner import JobStore, Stage, run_stages
from app.pipeline.stages import (
    brief,
    critic,
    curriculum_map,
    discover_sources,
    outline,
    package,
    verify_rank,
    write_module,
)
from app.providers.base import LLMProvider, Usage
from app.providers.fake import FakeProvider
from app.providers.registry import ProviderRegistry
from app.providers.usage import MeteredProvider, UsageMeter
from app.queue import JobQueue
from app.schemas.jobs import JobStatusName, StageName
from app.sources.base import Cache, SourceAdapter
from app.sources.fixed import FixedSourcesAdapter

log = logging.getLogger("polymath.pipeline")

# How long a module's other lessons wait for the first one's response to start (and its cache entry to exist).
CACHE_WARMUP_SECONDS = 8.0

STAGES: dict[StageName, Stage] = {
    "brief": brief.run,
    "curriculum_map": curriculum_map.run,
    "discover_sources": discover_sources.run,
    "verify_rank": verify_rank.run,
    "outline": outline.run,
    "write_module": write_module.run,
    "critic": critic.run,
    "package": package.run,
}


@dataclass
class BuildServices:
    sessionmaker: async_sessionmaker[AsyncSession]
    settings: Settings
    providers: ProviderRegistry
    bus: EventBus
    queue: JobQueue
    http: httpx.AsyncClient
    cache: Cache
    adapters: Sequence[SourceAdapter]
    stages: dict[StageName, Stage] = field(default_factory=lambda: dict(STAGES))
    mock_provider: LLMProvider = field(default_factory=FakeProvider)
    mock_adapters: Sequence[SourceAdapter] = field(default_factory=lambda: [FixedSourcesAdapter()])


async def execute_build(services: BuildServices, job_id: str, run: int) -> JobStatusName | None:
    """Runs (or resumes) the build. Returns how it ended, or None when this run had nothing to do (stale,
    finished or cancelled)."""
    sm, settings = services.sessionmaker, services.settings
    if not await jobs.claim(sm, job_id, run, settings):
        log.info("build run skipped", extra={"job_id": job_id, "run": run})
        return None
    async with sm() as session:
        job = await session.get(Job, job_id)
        assert job is not None
        token_id, mock, saved = job.token_id, job.mock, dict(job.stage_outputs)
        build = jobs.build_input(job)
        used = Usage(input_tokens=job.tokens_in, output_tokens=job.tokens_out)
    store = JobStore(sm, services.bus, settings, job_id)
    try:
        base: LLMProvider | None
        if mock:
            base, adapters, verify_links = services.mock_provider, services.mock_adapters, False
        else:
            base, adapters, verify_links = services.providers.router(build.provider), services.adapters, True
        if base is None:
            await store.fail("brief", "No AI provider is configured on this server.", (0, 0))
            return "failed"
        recorder = RecordingProvider(base, job_id)
        meter = UsageMeter.from_settings(settings)
        meter.usage = used
        ctx = BuildContext(
            job_id=job_id,
            brief=build.brief,
            provider=MeteredProvider(recorder, meter),
            meter=meter,
            http=services.http,
            cache=services.cache,
            settings=settings,
            adapters=adapters,
            verify_links=verify_links,
            cache_warmup_seconds=0.0 if mock else CACHE_WARMUP_SECONDS,
            calls=JobCallStore(sm, job_id, store.lock),
        )

        async def flush(r: RecordingProvider) -> None:
            await jobs.record_usage(sm, r.take())

        outcome = await run_stages(ctx, store, services.stages, saved, recorder, flush)
        log.info("build run ended", extra={"job_id": job_id, "run": run, "outcome": outcome or "cancelled"})
        return outcome
    finally:
        await jobs.dispatch(sm, services.queue, settings, token_id)
