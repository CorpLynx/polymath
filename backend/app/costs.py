"""Dollar costs of model calls, from the prices in providers.yaml, and a job's cost broken down by stage,
prompt and critic round. Used by GET /v1/admin/usage and the eval harness.

Thinking isn't reported separately by the API (it's billed as output), so it's estimated as the output tokens
minus the visible reply's size at about 3.5 characters per token. That's close enough to compare settings,
not for billing.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.db import ModelUsage
from app.schemas.base import APIModel

CHARS_PER_TOKEN = 3.5
BATCH_DISCOUNT = 0.5  # Message Batches cost half the normal token prices
MAX_PROBLEMS_SHOWN = 20


class Price(APIModel):
    input: float = 0
    cache_write: float = 0
    cache_read: float = 0
    output: float = 0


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
    """USD for one call. A model without a price counts as free."""
    price = models.get(row.model, Price())
    tokens = (
        (row.input_tokens or 0) * price.input
        + (row.cache_write_tokens or 0) * price.cache_write
        + (row.cache_read_tokens or 0) * price.cache_read
        + (row.output_tokens or 0) * price.output
    ) / 1_000_000
    if row.batch:
        tokens *= BATCH_DISCOUNT
    return tokens + (row.web_search_requests or 0) * searches.get(row.provider, 0) / 1000


def estimated_thinking(row: ModelUsage) -> int | None:
    """Output tokens beyond the visible reply, or None for rows recorded before reply sizes were kept."""
    if row.reply_chars is None:
        return None
    return max((row.output_tokens or 0) - round(row.reply_chars / CHARS_PER_TOKEN), 0)


class UsageGroup(APIModel):
    name: str
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    web_searches: int = 0
    estimated_thinking_tokens: int = 0  # over the calls whose reply size is known
    repairs: int = 0
    cutoff_retries: int = 0
    estimated_cost_usd: float = 0

    def add(self, row: ModelUsage, dollars: float) -> None:
        self.calls += 1
        self.input_tokens += row.input_tokens or 0
        self.output_tokens += row.output_tokens or 0
        self.cache_read_tokens += row.cache_read_tokens or 0
        self.cache_write_tokens += row.cache_write_tokens or 0
        self.web_searches += row.web_search_requests or 0
        self.estimated_thinking_tokens += estimated_thinking(row) or 0
        self.repairs += row.attempt == "repair"
        self.cutoff_retries += row.attempt == "cutoff_retry"
        self.estimated_cost_usd += dollars


class ProblemCount(APIModel):
    problem: str
    count: int


class JobUsage(APIModel):
    """One job's calls: totals, then by stage (in the order they ran), by prompt (most expensive first) and by
    critic round. `repairProblems` lists the kinds of problem that caused repair calls."""

    job_id: str
    total: UsageGroup
    stages: list[UsageGroup]
    prompts: list[UsageGroup]
    rounds: list[UsageGroup]
    repair_problems: list[ProblemCount]


def summarize(
    job_id: str, rows: Iterable[ModelUsage], models: Mapping[str, Price], searches: Mapping[str, float]
) -> JobUsage:
    total = UsageGroup(name="total")
    stages: dict[str, UsageGroup] = {}
    prompts: dict[str, UsageGroup] = {}
    rounds: dict[int, UsageGroup] = {}
    problems: dict[str, int] = {}
    for row in rows:
        dollars = cost(row, models, searches)
        total.add(row, dollars)
        stage = row.stage or "(none)"
        stages.setdefault(stage, UsageGroup(name=stage)).add(row, dollars)
        prompt = row.prompt_name or "(none)"
        prompts.setdefault(prompt, UsageGroup(name=prompt)).add(row, dollars)
        if row.round:
            rounds.setdefault(row.round, UsageGroup(name=f"round {row.round}")).add(row, dollars)
        for problem in row.problem_categories or []:
            problems[problem] = problems.get(problem, 0) + 1
    groups = [total, *stages.values(), *prompts.values(), *rounds.values()]
    for group in groups:
        group.estimated_cost_usd = round(group.estimated_cost_usd, 4)
    common = sorted(problems.items(), key=lambda item: -item[1])[:MAX_PROBLEMS_SHOWN]
    return JobUsage(
        job_id=job_id,
        total=total,
        stages=list(stages.values()),
        prompts=sorted(prompts.values(), key=lambda g: -g.estimated_cost_usd),
        rounds=[rounds[n] for n in sorted(rounds)],
        repair_problems=[ProblemCount(problem=p, count=n) for p, n in common],
    )
