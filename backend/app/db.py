"""Async SQLAlchemy engine, session factory and ORM models.

The backend stores no learner data: only access tokens now, and jobs, events and caches from M3 on.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# JSON columns are JSONB on Postgres and plain JSON (text) on SQLite, which the tests use.
JSONColumn = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """SQLite hands back naive datetimes; every timestamp this backend stores is UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    pass


class ApiToken(Base):
    """A device's access token. Only an HMAC of the token is stored; the token itself is shown once."""

    __tablename__ = "api_tokens"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class Job(Base):
    """A course build (and later revise, module content, file map). The status changes only through
    `JobStatus.transition`. `stage_outputs` holds each finished stage's output, so a failed or interrupted
    build resumes from the first stage without one; `result` is the finished CoursePackage.
    """

    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_token_status", "token_id", "status"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # "j_" + 16 hex characters
    token_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("api_tokens.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    # Built by api-mock: the worker runs it with the FakeProvider and fixed sources (see app.queue).
    mock: Mapped[bool] = mapped_column(Boolean, default=False)
    stage: Mapped[str | None] = mapped_column(String(40), default=None)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    input: Mapped[dict[str, Any]] = mapped_column(JSONColumn)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, default=None)
    stage_outputs: Mapped[dict[str, Any]] = mapped_column(JSONColumn, default=dict)
    # The eight StageStates as the app sees them (name, label, status, message), updated with each event.
    stages: Mapped[list[dict[str, Any]]] = mapped_column(JSONColumn, default=list)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONColumn, default=None)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    # Set when a queued build is handed to arq; it counts toward the token's running builds from then on.
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    # Incremented on every hand-off to arq. A worker run for an older number is stale and does nothing.
    runs: Mapped[int] = mapped_column(Integer, default=0)
    # The last job_events.seq handed out; incremented atomically when an event is added.
    event_seq: Mapped[int] = mapped_column(Integer, default=0)
    parent_id: Mapped[str | None] = mapped_column(
        String(40), ForeignKey("jobs.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # Moved PACKAGE_RETENTION_DAYS ahead on every status change; the purge cron deletes the job after it.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class JobEvent(Base):
    """One SSE event of a job, in order, replayed to clients that reconnect with Last-Event-ID."""

    __tablename__ = "job_events"
    __table_args__ = (UniqueConstraint("job_id", "seq", name="uq_job_events_job_id_seq"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String(40), ForeignKey("jobs.id", ondelete="CASCADE"))
    seq: Mapped[int] = mapped_column(Integer)
    event: Mapped[str] = mapped_column(String(20))  # stage, warning, done
    data: Mapped[dict[str, Any]] = mapped_column(JSONColumn)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class JobCall(Base):
    """A validated model reply inside a stage that hasn't finished, so a retry or a worker restart doesn't pay
    for it again. Keyed by a hash of the rendered request; deleted when its stage is saved and with the job.
    Holds the parsed output only, never the prompt."""

    __tablename__ = "job_calls"

    job_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    stage: Mapped[str] = mapped_column(String(40))
    result: Mapped[dict[str, Any]] = mapped_column(JSONColumn)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ModelUsage(Base):
    """Tokens of one model call, for GET /v1/admin/usage. No prompts or replies, and it outlives purged
    jobs."""

    __tablename__ = "model_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    job_id: Mapped[str | None] = mapped_column(String(40), default=None, index=True)
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    prompt_name: Mapped[str] = mapped_column(String(60), default="")
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0)
    web_search_requests: Mapped[int] = mapped_column(Integer, default=0)
    # Where the call sat and why it was made (migration 0004): "" and 0 outside a build's stages.
    stage: Mapped[str] = mapped_column(String(40), default="")
    round: Mapped[int] = mapped_column(Integer, default=0)  # the critic round
    attempt: Mapped[str] = mapped_column(String(20), default="first")  # first, repair, cutoff_retry
    # Characters of the visible reply, for estimating thinking tokens; null on rows from before 0004.
    reply_chars: Mapped[int | None] = mapped_column(Integer, default=None)
    batch: Mapped[bool] = mapped_column(Boolean, default=False)  # sent through a Message Batch
    # For repairs: the kinds of problem found (ids, numbers and quoted text removed), never model output.
    problem_categories: Mapped[list[str] | None] = mapped_column(JSONColumn, default=None)


def make_engine(database_url: str) -> AsyncEngine:
    return create_async_engine(database_url, pool_pre_ping=True)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with sessionmaker() as session:
        yield session
