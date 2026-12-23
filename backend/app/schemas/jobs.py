"""Build jobs as the app sees them: GET /v1/builds/{id} and the SSE events of /v1/builds/{id}/events."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from app.schemas.base import APIModel
from app.schemas.intake import Brief

StageName = Literal[
    "brief",
    "curriculum_map",
    "discover_sources",
    "verify_rank",
    "outline",
    "write_module",
    "critic",
    "package",
]
STAGES: tuple[StageName, ...] = (
    "brief",
    "curriculum_map",
    "discover_sources",
    "verify_rank",
    "outline",
    "write_module",
    "critic",
    "package",
)
StageStatus = Literal["pending", "running", "done", "warning", "failed"]
JobKind = Literal["build", "revise", "module_content", "file_map"]
JobStatusName = Literal["queued", "running", "needs_input", "succeeded", "failed", "cancelled"]

STAGE_LABELS: dict[StageName, str] = {
    "brief": "Reading your brief",
    "curriculum_map": "Mapping what to learn",
    "discover_sources": "Searching open textbooks, videos and papers",
    "verify_rank": "Checking and ranking sources",
    "outline": "Outlining modules and lessons",
    "write_module": "Writing module 1",
    "critic": "Reviewing the draft",
    "package": "Packaging the course",
}


class StartBuildRequest(APIModel):
    brief: Brief
    provider: str | None = None


class JobCreated(APIModel):
    job_id: str


class StageState(APIModel):
    name: StageName
    label: str
    status: StageStatus = "pending"
    message: str | None = None


class JobError(APIModel):
    """Same slugs as problem+json (`stage_failed`, `budget_exceeded`, ...).

    Never carries stack traces or provider text.
    """

    type: str
    title: str
    detail: str | None = None
    stage: StageName | None = None


class Job(APIModel):
    id: str
    kind: JobKind
    status: JobStatusName
    stage: StageName | None = None
    progress: float = 0
    stages: list[StageState]
    queue_position: int | None = None
    error: JobError | None = None
    created_at: datetime
    updated_at: datetime


class StageEvent(APIModel):
    """SSE `event: stage`."""

    job_id: str
    stage: StageName
    status: StageStatus
    progress: float
    message: str | None = None


class WarningEvent(APIModel):
    """SSE `event: warning`."""

    job_id: str
    stage: StageName
    message: str


class DoneEvent(APIModel):
    """SSE `event: done`."""

    job_id: str
    status: JobStatusName
    error: JobError | None = None


class BuildInput(APIModel):
    """What a build job stores as its input."""

    brief: Brief
    provider: str | None = None
