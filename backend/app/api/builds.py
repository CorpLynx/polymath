"""Course builds: start one, follow it (job status and an SSE event stream), fetch the package, cancel or
delete it, and retry a failed one. Every route is scoped to the calling token: another token's build is
`job_not_found`.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import jobs, safety
from app.config import Settings
from app.db import Job, JobEvent, get_session
from app.errors import ProblemError
from app.events import EventBus
from app.providers.registry import ProviderRegistry
from app.queue import JobQueue
from app.schemas.course_package import SCHEMA_VERSION
from app.schemas.jobs import Job as JobDTO
from app.schemas.jobs import JobCreated, StartBuildRequest
from app.security import CurrentToken
from app.statemachines import JobStatus

log = logging.getLogger("polymath.api")

router = APIRouter(prefix="/v1")
Session = Annotated[AsyncSession, Depends(get_session)]

# The stream re-reads job_events at least this often (the event bus usually wakes it sooner), and sends a
# `: ping` comment after this long without events, so the app knows the connection is alive.
POLL_SECONDS = 5.0
PING_SECONDS = 15.0


def _state(request: Request) -> tuple[Settings, async_sessionmaker[AsyncSession], JobQueue, EventBus]:
    s = request.app.state
    return s.settings, s.sessionmaker, s.queue, s.bus


def _brief_errors(exc: ValidationError) -> list[dict[str, Any]]:
    return [{"loc": [str(p) for p in e["loc"]], "msg": e["msg"]} for e in exc.errors(include_url=False)]


@router.post("/builds", status_code=202, response_model=JobCreated, response_model_by_alias=True)
async def start_build(
    request: Request, principal: CurrentToken, session: Session, body: Annotated[Any, Body()]
) -> JobCreated:
    """Starts a build from a confirmed brief (202). It waits in the queue while two of the token's builds
    run."""
    settings, sessionmaker, queue, _ = _state(request)
    try:
        start = StartBuildRequest.model_validate(body)
    except ValidationError as exc:
        raise ProblemError(
            "invalid_brief", 422, "Some fields of the brief need fixing.", errors=_brief_errors(exc)
        ) from exc
    b = start.brief
    if (declined := safety.screen([b.topic, b.scope, b.goal, b.reason, b.notes])) is not None:
        raise ProblemError("topic_declined", 422, safety.problem_detail(declined))
    registry: ProviderRegistry = request.app.state.providers
    if not settings.mock_mode and registry.router(start.provider) is None:
        raise ProblemError("provider_unavailable", 503, "No AI provider is configured on this server.")
    job = await jobs.create_build(
        session, token_id=principal.token_id, body=start, mock=settings.mock_mode, settings=settings
    )
    await jobs.dispatch(sessionmaker, queue, settings, principal.token_id)
    return JobCreated(job_id=job.id)


@router.get("/builds/{job_id}", response_model=JobDTO, response_model_by_alias=True)
async def get_build(job_id: str, principal: CurrentToken, session: Session) -> JobDTO:
    job = await jobs.owned_job(session, job_id, principal.token_id)
    return jobs.to_dto(job, await jobs.queue_position(session, job))


@router.get("/builds/{job_id}/package")
async def get_package(
    job_id: str, request: Request, principal: CurrentToken, session: Session
) -> JSONResponse:
    """The finished CoursePackage; 409 until the build has succeeded."""
    schema = request.headers.get("x-client-schema")
    if schema is not None and schema.strip() != str(SCHEMA_VERSION):
        raise ProblemError(
            "schema_unsupported", 406, f"This server makes course packages of version {SCHEMA_VERSION}."
        )
    job = await jobs.owned_job(session, job_id, principal.token_id)
    if job.status != JobStatus.SUCCEEDED.value or job.result is None:
        raise ProblemError("invalid_request", 409, "The build hasn't finished yet.")
    return JSONResponse(job.result)


@router.delete("/builds/{job_id}", status_code=204)
async def delete_build(job_id: str, request: Request, principal: CurrentToken, session: Session) -> Response:
    """Cancels an unfinished build, or deletes a finished one."""
    settings, _, _, bus = _state(request)
    job = await jobs.owned_job(session, job_id, principal.token_id, lock=True)
    seq = await jobs.cancel_or_delete(session, job, settings)
    if seq is not None:
        await bus.publish(job_id, seq)
    return Response(status_code=204)


@router.post("/builds/{job_id}/retry", response_model=JobCreated, response_model_by_alias=True)
async def retry_build(job_id: str, request: Request, principal: CurrentToken, session: Session) -> JobCreated:
    """Runs a failed or paused build again from its first stage without saved output. Same job id."""
    settings, _, queue, _ = _state(request)
    job = await jobs.owned_job(session, job_id, principal.token_id, lock=True)
    previous_error = job.error
    run = await jobs.prepare_retry(session, job, settings)
    if not await queue.enqueue_build(job_id, run):
        job = await jobs.owned_job(session, job_id, principal.token_id, lock=True)
        jobs.set_status(job, JobStatus.FAILED, settings)
        job.error = previous_error
        await session.commit()
        raise ProblemError(
            "internal_error", 503, "The build queue isn't reachable right now. Try again in a moment."
        )
    return JobCreated(job_id=job_id)


def _parse_last_event_id(value: str | None) -> int:
    try:
        return max(int(value or 0), 0)
    except ValueError:
        return 0


def format_event(event: JobEvent) -> str:
    data = json.dumps(event.data, ensure_ascii=False, separators=(",", ":"))
    return f"id: {event.seq}\nevent: {event.event}\ndata: {data}\n\n"


@router.get("/builds/{job_id}/events")
async def build_events(
    job_id: str,
    request: Request,
    principal: CurrentToken,
    session: Session,
) -> StreamingResponse:
    """SSE: `stage`, `warning` and `done` events from after Last-Event-ID (header, or `lastEventId` in the
    query), then live ones. A `: ping` comment every 15 s keeps the connection alive; the stream ends after
    `done`, or right away for a finished build whose events were all seen."""
    _, sessionmaker, _, bus = _state(request)
    await jobs.owned_job(session, job_id, principal.token_id)
    header = request.headers.get("last-event-id")
    after = _parse_last_event_id(header or request.query_params.get("lastEventId"))

    async def stream() -> AsyncIterator[str]:
        last, quiet = after, 0.0
        async with bus.subscribe(job_id) as subscription:
            while True:
                async with sessionmaker() as s:
                    events = await jobs.events_after(s, job_id, last)
                    job = await s.get(Job, job_id)
                for event in events:
                    yield format_event(event)
                    last = event.seq
                    if event.event == "done":
                        return
                if job is None or (not events and jobs.is_settled(job) and job.event_seq <= last):
                    return
                if events:
                    quiet = 0.0
                if await subscription.wait(POLL_SECONDS):
                    continue
                quiet += POLL_SECONDS
                if quiet >= PING_SECONDS:
                    quiet = 0.0
                    yield ": ping\n\n"

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
