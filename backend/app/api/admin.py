"""GET /v1/admin/usage: tokens and estimated cost per day and provider, from the model_usage table (admin
token only). Prices per model are in providers.yaml; a model without a price counts as free."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

import yaml
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import ModelUsage, as_utc, get_session, utcnow
from app.schemas.base import APIModel
from app.security import Principal, require_admin

router = APIRouter(prefix="/v1/admin")


class Price(APIModel):
    input: float = 0
    cache_write: float = 0
    cache_read: float = 0
    output: float = 0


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


@lru_cache(maxsize=4)
def load_prices(path: Path) -> tuple[dict[str, Price], dict[str, float]]:
    """Per-model prices (USD per million tokens) and per-provider web search prices (per 1,000)."""
    config = yaml.safe_load(path.read_text()) or {}
    return prices_from(config)


def prices_from(config: Mapping[str, Any]) -> tuple[dict[str, Price], dict[str, float]]:
    models: dict[str, Price] = {}
    searches: dict[str, float] = {}
    for provider, entry in config.items():
        if not isinstance(entry, dict):
            continue
        for model, price in (entry.get("prices") or {}).items():
            models[str(model)] = Price.model_validate(price)
        searches[str(provider)] = float(entry.get("web_search_per_1000", 0))
    return models, searches


def cost(row: ModelUsage, models: Mapping[str, Price], searches: Mapping[str, float]) -> float:
    price = models.get(row.model, Price())
    tokens = (
        row.input_tokens * price.input
        + row.cache_write_tokens * price.cache_write
        + row.cache_read_tokens * price.cache_read
        + row.output_tokens * price.output
    ) / 1_000_000
    return tokens + row.web_search_requests * searches.get(row.provider, 0) / 1000


@router.get("/usage", response_model=UsageReport, response_model_by_alias=True)
async def usage(
    request: Request,
    _: Annotated[Principal, Depends(require_admin)],
    session: Annotated[AsyncSession, Depends(get_session)],
    days: Annotated[int, Query(ge=1, le=366)] = 30,
) -> UsageReport:
    since = (utcnow() - timedelta(days=days - 1)).date()
    models, searches = load_prices(request.app.state.settings.providers_config)
    window = select(ModelUsage).where(ModelUsage.created_at >= utcnow() - timedelta(days=days))
    rows = await session.scalars(window)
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
    return UsageReport(since=since, days=days_out, total_estimated_cost_usd=total)
