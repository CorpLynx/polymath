"""GET /v1/admin/usage: tokens and estimated cost per day and provider, from the model_usage table (admin
token only). With `jobId`, one job's calls broken down by stage, prompt and critic round. Prices per model are
in providers.yaml; a model without a price counts as free."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.costs import JobUsage, Price, cost, load_prices, prices_from, summarize
from app.db import ModelUsage, as_utc, get_session, utcnow
from app.errors import ProblemError
from app.schemas.base import APIModel
from app.security import Principal, require_admin

__all__ = ["Price", "cost", "prices_from", "router"]

router = APIRouter(prefix="/v1/admin")


class UsageDay(APIModel):
    date: date
    provider: str
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    web_searches: int = 0
    estimated_cost_usd: float = 0


class UsageReport(APIModel):
    since: date
    days: list[UsageDay]
    total_estimated_cost_usd: float
    job: JobUsage | None = None  # with ?jobId=


@router.get("/usage", response_model=UsageReport, response_model_by_alias=True)
async def usage(
    request: Request,
    _: Annotated[Principal, Depends(require_admin)],
    session: Annotated[AsyncSession, Depends(get_session)],
    days: Annotated[int, Query(ge=1, le=366)] = 30,
    job_id: Annotated[str | None, Query(alias="jobId", max_length=40)] = None,
) -> UsageReport:
    since = (utcnow() - timedelta(days=days - 1)).date()
    models, searches = load_prices(request.app.state.settings.providers_config)
    if job_id is None:
        query = select(ModelUsage).where(ModelUsage.created_at >= utcnow() - timedelta(days=days))
    else:  # every call of the job, whatever its age
        query = select(ModelUsage).where(ModelUsage.job_id == job_id).order_by(ModelUsage.id)
    rows = list(await session.scalars(query))
    if job_id is not None and not rows:
        raise ProblemError("job_not_found", 404, "No model calls are recorded for this job.")
    if job_id is not None:
        since = min(as_utc(row.created_at).date() for row in rows)
    totals: dict[tuple[date, str], UsageDay] = {}
    for row in rows:
        day = as_utc(row.created_at).date()
        if day < since:
            continue
        entry = totals.setdefault((day, row.provider), UsageDay(date=day, provider=row.provider))
        entry.calls += 1
        entry.input_tokens += row.input_tokens
        entry.output_tokens += row.output_tokens
        entry.cache_read_tokens += row.cache_read_tokens
        entry.cache_write_tokens += row.cache_write_tokens
        entry.web_searches += row.web_search_requests
        entry.estimated_cost_usd += cost(row, models, searches)
    days_out = sorted(totals.values(), key=lambda d: (d.date, d.provider), reverse=True)
    for d in days_out:
        d.estimated_cost_usd = round(d.estimated_cost_usd, 4)
    total = round(sum(d.estimated_cost_usd for d in days_out), 4)
    job = summarize(job_id, rows, models, searches) if job_id is not None else None
    return UsageReport(since=since, days=days_out, total_estimated_cost_usd=total, job=job)
