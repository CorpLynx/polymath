"""Runs a build's eight stages in order, saving each one's output so the build resumes where it stopped.

A stage that raises is run once more; a second failure fails the job with `stage_failed` (the detail names the
stage and says why in plain words, never with model or provider text). Going over the token budget pauses the
job (`needs_input`, `budget_exceeded`) without a retry. Cancellation is checked between stages: a cancelled
job gets no more events.

`JobStore` is the runner's only way to change the job. Each change is one short transaction on the locked job
row, followed by a publish on the event bus so open SSE streams wake up.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import jobs
from app.config import Settings
from app.db import Job
from app.events import EventBus
from app.pipeline.context import BuildContext, RecordingProvider, StageError, StageResult
from app.providers.base import (
    BudgetExceeded,
    CapabilityMissing,
    ModelRefused,
    ProviderUnavailable,
    StructuredOutputInvalid,
)
from app.schemas.course_package import StageRecord
from app.schemas.jobs import (
    STAGE_LABELS,
    STAGES,
    DoneEvent,
    JobError,
    JobStatusName,
    StageEvent,
    StageName,
    StageStatus,
    WarningEvent,
)
from app.statemachines import JobStatus

log = logging.getLogger("polymath.pipeline")

Stage = Callable[[BuildContext], Awaitable[StageResult]]

# Share of the build's progress each stage accounts for (writing module 1 takes longest).
STAGE_WEIGHTS: dict[StageName, float] = {
    "brief": 0.02,
    "curriculum_map": 0.10,
    "discover_sources": 0.13,
    "verify_rank": 0.15,
    "outline": 0.15,
    "write_module": 0.30,
    "critic": 0.12,
    "package": 0.03,
}
ATTEMPTS = 2


def progress_before(stage: StageName) -> float:
    return round(sum(STAGE_WEIGHTS[s] for s in STAGES[: STAGES.index(stage)]), 3)


def progress_after(stage: StageName) -> float:
    return round(progress_before(stage) + STAGE_WEIGHTS[stage], 3)


def failure_reason(exc: BaseException) -> str:
    """Why a stage failed, in words safe to show the learner."""
    if isinstance(exc, StageError):
        return str(exc)
    if isinstance(exc, ProviderUnavailable):
        return "The AI provider wasn't available."
    if isinstance(exc, StructuredOutputInvalid):
        return "The AI's answer couldn't be used."
    if isinstance(exc, ModelRefused):
        return "The AI declined to write this part."
    if isinstance(exc, CapabilityMissing):
        return "The chosen AI provider can't do this step."
    return "Something went wrong on the server."


class StageStore(Protocol):
    """Where the runner records progress: the database for real jobs, memory for the eval harness. Every
    method returns False once the build should stop (it was cancelled)."""

    async def start_stage(self, stage: StageName, message: str | None = None) -> bool: ...

    async def finish_stage(
        self, stage: StageName, saved: dict[str, Any], result: StageResult, tokens: tuple[int, int]
    ) -> bool: ...

    async def succeed(self, package: dict[str, Any], tokens: tuple[int, int]) -> bool: ...

    async def fail(self, stage: StageName, reason: str, tokens: tuple[int, int]) -> bool: ...

    async def pause_for_budget(self, stage: StageName, tokens: tuple[int, int]) -> bool: ...


@dataclass
class MemoryStageStore:
    """Keeps a build's outcome in memory (the eval harness): the package, or the failed stage and reason, and
    each finished stage's saved entry (for replay runs)."""

    messages: list[tuple[StageName, str]] = field(default_factory=list)
    stages: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    package: dict[str, Any] | None = None
    failed: tuple[StageName, str] | None = None
    tokens: tuple[int, int] = (0, 0)

    async def start_stage(self, stage: StageName, message: str | None = None) -> bool:
        if message:
            self.messages.append((stage, message))
        return True

    async def finish_stage(
        self, stage: StageName, saved: dict[str, Any], result: StageResult, tokens: tuple[int, int]
    ) -> bool:
        self.warnings += result.warnings
        self.tokens = tokens
        self.stages[stage] = saved
        return True

    async def succeed(self, package: dict[str, Any], tokens: tuple[int, int]) -> bool:
        self.package, self.tokens = package, tokens
        return True

    async def fail(self, stage: StageName, reason: str, tokens: tuple[int, int]) -> bool:
        self.failed, self.tokens = (stage, reason), tokens
        return True

    async def pause_for_budget(self, stage: StageName, tokens: tuple[int, int]) -> bool:
        self.failed, self.tokens = (stage, "over the token budget"), tokens
        return True


class JobStore:
    """The runner's writes to one job. Every method returns False when the job is no longer running
    (cancelled meanwhile), so the runner stops."""

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        bus: EventBus,
        settings: Settings,
        job_id: str,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.bus = bus
        self.settings = settings
        self.job_id = job_id
        # Lessons are written in parallel and each reports progress: one write at a time within this run (the
        # row lock covers other processes, such as the API cancelling). The run's saved calls use it too.
        self.lock = asyncio.Lock()

    async def _change(self, apply: Callable[[AsyncSession, Job], list[int]]) -> bool:
        async with self.lock, self.sessionmaker() as session:
            job = await session.get(Job, self.job_id, with_for_update=True)
            if job is None or job.status != JobStatus.RUNNING.value:
                return False
            seqs = apply(session, job)
            await session.commit()
        for seq in seqs:
            await self.bus.publish(self.job_id, seq)
        return True

    @staticmethod
    def _stage_event(
        session: AsyncSession,
        job: Job,
        stage: StageName,
        status: StageStatus,
        progress: float,
        message: str | None,
    ) -> int:
        jobs.set_stage(job, stage, status, message)
        job.stage = stage
        job.progress = progress
        return jobs.add_event(
            session,
            job,
            "stage",
            StageEvent(job_id=job.id, stage=stage, status=status, progress=progress, message=message),
        )

    async def start_stage(self, stage: StageName, message: str | None = None) -> bool:
        progress = progress_before(stage)
        return await self._change(
            lambda s, job: [self._stage_event(s, job, stage, "running", progress, message)]
        )

    async def finish_stage(
        self, stage: StageName, saved: dict[str, Any], result: StageResult, tokens: tuple[int, int]
    ) -> bool:
        def apply(session: AsyncSession, job: Job) -> list[int]:
            job.stage_outputs = {**job.stage_outputs, stage: saved}
            job.tokens_in, job.tokens_out = tokens
            seqs = [
                jobs.add_event(session, job, "warning", WarningEvent(job_id=job.id, stage=stage, message=w))
                for w in result.warnings
            ]
            status: StageStatus = "warning" if result.warnings else "done"
            seqs.append(self._stage_event(session, job, stage, status, progress_after(stage), result.message))
            return seqs

        return await self._change(apply)

    async def _end(
        self,
        stage: StageName,
        status: JobStatus,
        *,
        stage_status: StageStatus,
        message: str | None,
        error: JobError | None = None,
        result: dict[str, Any] | None = None,
        tokens: tuple[int, int],
    ) -> bool:
        def apply(session: AsyncSession, job: Job) -> list[int]:
            job.tokens_in, job.tokens_out = tokens
            progress = progress_after(stage) if status == JobStatus.SUCCEEDED else progress_before(stage)
            seq = self._stage_event(session, job, stage, stage_status, progress, message)
            jobs.set_status(job, status, self.settings)
            job.error = jobs.dump(error) if error else None
            if result is not None:
                job.result = result
            done = jobs.add_event(
                session, job, "done", DoneEvent(job_id=job.id, status=status.value, error=error)
            )
            return [seq, done]

        return await self._change(apply)

    async def succeed(self, package: dict[str, Any], tokens: tuple[int, int]) -> bool:
        return await self._end(
            "package", JobStatus.SUCCEEDED, stage_status="done", message=None, result=package, tokens=tokens
        )

    async def fail(self, stage: StageName, reason: str, tokens: tuple[int, int]) -> bool:
        error = JobError(
            type="stage_failed",
            title="A build stage failed",
            detail=f"{STAGE_LABELS[stage]} failed twice: {reason} Retrying picks up from this step.",
            stage=stage,
        )
        return await self._end(
            stage,
            JobStatus.FAILED,
            stage_status="failed",
            message="This step failed twice.",
            error=error,
            tokens=tokens,
        )

    async def pause_for_budget(self, stage: StageName, tokens: tuple[int, int]) -> bool:
        error = JobError(
            type="budget_exceeded",
            title="Build would exceed its token budget",
            detail="This course would need more AI work than the server allows for one build.",
            stage=stage,
        )
        return await self._end(
            stage,
            JobStatus.NEEDS_INPUT,
            stage_status="warning",
            message="Paused: over the token budget",
            error=error,
            tokens=tokens,
        )


async def run_stages(
    ctx: BuildContext,
    store: StageStore,
    stages: dict[StageName, Stage],
    saved: dict[str, Any],
    recorder: RecordingProvider | None = None,
    on_usage: Callable[[RecordingProvider], Awaitable[None]] | None = None,
) -> JobStatusName | None:
    """Runs every stage without saved output. Returns how the job ended, or None if it was cancelled."""
    for name, entry in saved.items():
        ctx.outputs[name] = entry.get("output")
        ctx.records += [StageRecord.model_validate(r) for r in entry.get("records", [])]
        ctx.warnings += list(entry.get("warnings", []))

    def tokens() -> tuple[int, int]:
        return ctx.meter.usage.total_input, ctx.meter.usage.output_tokens

    async def flush_usage() -> None:
        if recorder is not None and on_usage is not None:
            await on_usage(recorder)

    for name in STAGES:
        if name in saved:
            continue
        ctx.stage = name
        if not await store.start_stage(name):
            return None

        async def report(message: str, stage: StageName = name) -> None:
            await store.start_stage(stage, message)

        ctx.report = report
        result: StageResult | None = None
        for attempt in range(1, ATTEMPTS + 1):
            ctx.stage_records = []
            try:
                result = await stages[name](ctx)
                break
            except BudgetExceeded:
                await flush_usage()
                log.info("build over budget", extra={"job_id": ctx.job_id, "stage": name})
                await store.pause_for_budget(name, tokens())
                return "needs_input"
            except Exception as exc:
                log.warning(
                    "stage failed",
                    extra={
                        "job_id": ctx.job_id,
                        "stage": name,
                        "attempt": attempt,
                        "error": type(exc).__name__,
                    },
                    exc_info=not isinstance(exc, StageError),
                )
                if attempt == ATTEMPTS:
                    await flush_usage()
                    await store.fail(name, failure_reason(exc), tokens())
                    return "failed"
                if not await store.start_stage(name, "Trying this step again"):
                    return None
        assert result is not None
        await flush_usage()
        ctx.records += ctx.stage_records
        ctx.warnings += result.warnings
        ctx.outputs[name] = result.output
        if name == "package":
            succeeded = await store.succeed(result.output, tokens())
            await ctx.calls.clear(name)
            return "succeeded" if succeeded else None
        entry = {
            "output": _jsonable(result.output),
            "records": [r.model_dump(mode="json") for r in ctx.stage_records],
            "warnings": result.warnings,
        }
        saved_stage = await store.finish_stage(name, entry, result, tokens())
        await ctx.calls.clear(name)  # the stage's output is saved, so its calls aren't needed again
        if not saved_stage:
            return None
    return None


def _jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return jobs.dump(value)
    return value
