"""Build jobs in the database: creating them, reading them as the app sees them, their events, dispatch to the
worker, cancel, retry and purge.

A job's status changes only through `JobStatus.transition`. Writes that race (the worker finishing a stage
while the API cancels) lock the job row first (`FOR UPDATE` on Postgres; SQLite, in tests, locks the whole
database).

Dispatch keeps at most `MAX_CONCURRENT_BUILDS_PER_TOKEN` builds of a token active: a queued build waits in the
database (and reports its `queue_position`) until a slot frees up, then it's handed to arq. Each hand-off
bumps `jobs.runs`; a worker run for an older number is stale and does nothing.
"""

from __future__ import annotations

import logging
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db import Job, JobCall, JobEvent, ModelUsage, as_utc, utcnow
from app.errors import ProblemError
from app.queue import JobQueue
from app.schemas.jobs import (
    STAGE_LABELS,
    STAGES,
    BuildInput,
    DoneEvent,
    JobError,
    StageName,
    StageState,
    StageStatus,
    StartBuildRequest,
)
from app.schemas.jobs import Job as JobDTO
from app.statemachines import JobStatus

log = logging.getLogger("polymath.jobs")

EventName = Literal["stage", "warning", "done"]
ACTIVE = (JobStatus.QUEUED.value, JobStatus.RUNNING.value)
# A build handed to arq that hasn't started after this long is handed over again (Redis lost it, or the worker
# died before taking it). The old run becomes stale.
STALE_DISPATCH = timedelta(minutes=30)


def new_job_id() -> str:
    return "j_" + secrets.token_hex(8)


def initial_stages() -> list[dict[str, Any]]:
    return [StageState(name=name, label=STAGE_LABELS[name]).model_dump(mode="json") for name in STAGES]


def dump(model: BaseModel) -> dict[str, Any]:
    """camelCase JSON, as stored in the job columns and sent to the app."""
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


def is_settled(job: Job) -> bool:
    """Not queued or running: the worker isn't working on it (succeeded, failed, paused or cancelled)."""
    return job.status not in ACTIVE


# --- reading ------------------------------------------------------------------------------------------------


async def owned_job(session: AsyncSession, job_id: str, token_id: uuid.UUID, *, lock: bool = False) -> Job:
    """The job if this token created it. Another token's job is reported as not found, like a missing one."""
    stmt = select(Job).where(Job.id == job_id, Job.token_id == token_id)
    if lock:
        stmt = stmt.with_for_update()
    job = await session.scalar(stmt)
    if job is None:
        raise ProblemError("job_not_found", 404, "This build expired or was deleted.")
    return job


async def queue_position(session: AsyncSession, job: Job) -> int | None:
    """1 for the next build of this token to start; None once it has been handed to the worker."""
    if job.status != JobStatus.QUEUED or job.dispatched_at is not None:
        return None
    ahead = await session.scalar(
        select(func.count())
        .select_from(Job)
        .where(
            Job.token_id == job.token_id,
            Job.status == JobStatus.QUEUED.value,
            Job.dispatched_at.is_(None),
            Job.created_at < job.created_at,
        )
    )
    return int(ahead or 0) + 1


def to_dto(job: Job, position: int | None = None) -> JobDTO:
    return JobDTO(
        id=job.id,
        kind=job.kind,
        status=job.status,
        stage=job.stage,
        progress=job.progress,
        stages=[StageState.model_validate(s) for s in job.stages],
        queue_position=position,
        error=JobError.model_validate(job.error) if job.error else None,
        created_at=as_utc(job.created_at),
        updated_at=as_utc(job.updated_at),
    )


def build_input(job: Job) -> BuildInput:
    return BuildInput.model_validate(job.input)


async def events_after(session: AsyncSession, job_id: str, after: int, limit: int = 500) -> list[JobEvent]:
    rows = await session.scalars(
        select(JobEvent)
        .where(JobEvent.job_id == job_id, JobEvent.seq > after)
        .order_by(JobEvent.seq)
        .limit(limit)
    )
    return list(rows)


# --- writing ------------------------------------------------------------------------------------------------


def set_status(job: Job, to: JobStatus, settings: Settings) -> None:
    """Moves the job along the state machine (InvalidTransition otherwise) and its expiry 30 days ahead."""
    job.status = JobStatus(job.status).transition(to).value
    now = utcnow()
    job.updated_at = now
    job.expires_at = now + timedelta(days=settings.package_retention_days)


def set_stage(job: Job, name: StageName, status: StageStatus, message: str | None = None) -> None:
    stages = [dict(s) for s in job.stages]  # a new list, so SQLAlchemy sees the JSON change
    for stage in stages:
        if stage["name"] == name:
            stage["status"] = status
            stage["message"] = message
    job.stages = stages
    job.updated_at = utcnow()


def add_event(session: AsyncSession, job: Job, event: EventName, payload: BaseModel) -> int:
    """Adds the next event of the job (commit, then publish the returned seq on the event bus)."""
    job.event_seq += 1
    session.add(JobEvent(job_id=job.id, seq=job.event_seq, event=event, data=dump(payload)))
    return job.event_seq


async def create_build(
    session: AsyncSession, *, token_id: uuid.UUID, body: StartBuildRequest, mock: bool, settings: Settings
) -> Job:
    pending = await session.scalar(
        select(func.count()).select_from(Job).where(Job.token_id == token_id, Job.status.in_(ACTIVE))
    )
    if int(pending or 0) >= settings.max_pending_builds_per_token:
        raise ProblemError(
            "rate_limited",
            429,
            f"You already have {pending} builds waiting or running. Try again when one has finished.",
            retry_after=60,
        )
    now = utcnow()
    job = Job(
        id=new_job_id(),
        token_id=token_id,
        kind="build",
        status=JobStatus.QUEUED.value,
        mock=mock,
        input=dump(BuildInput(brief=body.brief, provider=body.provider)),
        stage_outputs={},
        stages=initial_stages(),
        created_at=now,
        updated_at=now,
        expires_at=now + timedelta(days=settings.package_retention_days),
    )
    session.add(job)
    await session.commit()
    return job


async def _active_count(session: AsyncSession, token_id: uuid.UUID, *, excluding: str | None = None) -> int:
    """Running builds plus queued ones already handed to the worker."""
    stmt = (
        select(func.count())
        .select_from(Job)
        .where(
            Job.token_id == token_id,
            or_(
                Job.status == JobStatus.RUNNING.value,
                and_(Job.status == JobStatus.QUEUED.value, Job.dispatched_at.is_not(None)),
            ),
        )
    )
    if excluding is not None:
        stmt = stmt.where(Job.id != excluding)
    return int(await session.scalar(stmt) or 0)


async def dispatch(
    sessionmaker: async_sessionmaker[AsyncSession], queue: JobQueue, settings: Settings, token_id: uuid.UUID
) -> list[str]:
    """Hands this token's oldest waiting builds to the worker while it has free slots. Returns their ids."""
    async with sessionmaker() as session:
        room = settings.max_concurrent_builds_per_token - await _active_count(session, token_id)
        if room <= 0:
            return []
        rows = list(
            await session.scalars(
                select(Job)
                .where(
                    Job.token_id == token_id,
                    Job.status == JobStatus.QUEUED.value,
                    Job.dispatched_at.is_(None),
                )
                .order_by(Job.created_at)
                .limit(room)
                .with_for_update(skip_locked=True)
            )
        )
        handed: list[tuple[str, int]] = []
        for job in rows:
            job.dispatched_at = utcnow()
            job.runs += 1
            handed.append((job.id, job.runs))
        await session.commit()
    started: list[str] = []
    for job_id, run in handed:
        if await queue.enqueue_build(job_id, run):
            started.append(job_id)
            continue
        async with sessionmaker() as session:  # the queue is down: wait in the database for the cron
            row = await session.get(Job, job_id, with_for_update=True)
            if row is not None and row.runs == run and row.status == JobStatus.QUEUED.value:
                row.dispatched_at = None
                await session.commit()
    return started


async def dispatch_all(
    sessionmaker: async_sessionmaker[AsyncSession], queue: JobQueue, settings: Settings
) -> list[str]:
    """For the worker's cron: hands over stale dispatches again, then dispatches every token with waiting
    builds (after Redis was down, or when a slot freed without a dispatch)."""
    async with sessionmaker() as session:
        stale_before = utcnow() - STALE_DISPATCH
        stale = await session.scalars(
            select(Job)
            .where(Job.status == JobStatus.QUEUED.value, Job.dispatched_at < stale_before)
            .with_for_update(skip_locked=True)
        )
        for job in stale:
            log.warning("re-dispatching a stale build", extra={"job_id": job.id})
            job.dispatched_at = None
        await session.commit()
        tokens = list(
            await session.scalars(
                select(Job.token_id)
                .where(Job.status == JobStatus.QUEUED.value, Job.dispatched_at.is_(None))
                .distinct()
            )
        )
    started: list[str] = []
    for token_id in tokens:
        started += await dispatch(sessionmaker, queue, settings, token_id)
    return started


async def claim(
    sessionmaker: async_sessionmaker[AsyncSession], job_id: str, run: int, settings: Settings
) -> bool:
    """The worker starts run `run` of a build: queued becomes running. A running build is resumed (the worker
    died mid-build and arq ran it again). False for a stale run or a build that's no longer active."""
    async with sessionmaker() as session:
        job = await session.get(Job, job_id, with_for_update=True)
        if job is None or job.runs != run or job.status not in ACTIVE:
            return False
        if job.status == JobStatus.QUEUED.value:
            set_status(job, JobStatus.RUNNING, settings)
            await session.commit()
        return True


async def cancel_or_delete(session: AsyncSession, job: Job, settings: Settings) -> int | None:
    """DELETE /v1/builds/{id}: cancels an unfinished build (returns the `done` event's seq, to publish) or
    deletes a finished one (returns None)."""
    if JobStatus(job.status).is_finished:
        await session.execute(delete(JobEvent).where(JobEvent.job_id == job.id))
        await session.execute(delete(JobCall).where(JobCall.job_id == job.id))
        await session.delete(job)
        await session.commit()
        return None
    set_status(job, JobStatus.CANCELLED, settings)
    seq = add_event(session, job, "done", DoneEvent(job_id=job.id, status="cancelled"))
    await session.commit()
    return seq


async def prepare_retry(session: AsyncSession, job: Job, settings: Settings) -> int:
    """POST /v1/builds/{id}/retry: a failed or paused build runs again from its first stage without saved
    output. Returns the run number to enqueue."""
    if job.status not in (JobStatus.FAILED.value, JobStatus.NEEDS_INPUT.value):
        raise ProblemError("invalid_request", 409, "Only a failed or paused build can be retried.")
    active = await _active_count(session, job.token_id, excluding=job.id)
    if active >= settings.max_concurrent_builds_per_token:
        raise ProblemError(
            "rate_limited",
            429,
            f"{active} of your builds are already running. Retry when one has finished.",
            retry_after=60,
        )
    set_status(job, JobStatus.RUNNING, settings)
    if job.error and (stage := job.error.get("stage")):
        set_stage(job, stage, "pending")
    job.error = None
    job.dispatched_at = utcnow()
    job.runs += 1
    await session.commit()
    return job.runs


async def record_usage(sessionmaker: async_sessionmaker[AsyncSession], rows: list[ModelUsage]) -> None:
    """Stores model calls for GET /v1/admin/usage. Never fails the caller."""
    if not rows:
        return
    try:
        async with sessionmaker() as session:
            session.add_all(rows)
            await session.commit()
    except Exception:
        log.warning("couldn't store model usage", exc_info=True)


async def purge_expired(sessionmaker: async_sessionmaker[AsyncSession], now: datetime | None = None) -> int:
    """Deletes jobs (and their events and packages) past `expires_at`. Returns how many."""
    now = now or utcnow()
    async with sessionmaker() as session:
        ids = list(await session.scalars(select(Job.id).where(Job.expires_at < now)))
        if ids:
            await session.execute(delete(JobEvent).where(JobEvent.job_id.in_(ids)))
            await session.execute(delete(JobCall).where(JobCall.job_id.in_(ids)))
            await session.execute(delete(Job).where(Job.id.in_(ids)))
            await session.commit()
    return len(ids)
