"""Token accounting: one structured log line per model call, and a per-job meter for MAX_BUILD_TOKENS.

Log lines carry names, timings and token counts only. Prompts, replies and provider error text are never
logged.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from app.config import Settings
from app.providers.base import (
    BudgetExceeded,
    CompletionRequest,
    CompletionResult,
    LLMProvider,
    StreamEvent,
    TextPart,
    Usage,
)
from app.schemas.providers import Capabilities, ModelRole

log = logging.getLogger("polymath.ai")


def log_model_call(
    req: CompletionRequest,
    *,
    provider: str,
    model: str,
    latency_ms: float,
    usage: Usage | None = None,
    status: str = "ok",
    attempts: int = 1,
    stop_reason: str = "",
    stream: bool = False,
) -> None:
    """One JSON line per model call (including its retries). `status` is "ok" or the error class name."""
    usage = usage or Usage()
    log.info(
        "model_call",
        extra={
            "provider": provider,
            "model": model,
            "role": req.role,
            "prompt_name": req.prompt_name,
            "prompt_version": req.prompt_version,
            "latency_ms": round(latency_ms, 1),
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cache_read_tokens": usage.cache_read_tokens,
            "cache_write_tokens": usage.cache_write_tokens,
            "web_searches": usage.web_search_requests,
            "status": status,
            "attempts": attempts,
            "stop_reason": stop_reason,
            "stream": stream,
        },
    )


def estimate_input_tokens(req: CompletionRequest) -> int:
    """A rough input size (4 characters per token, 1,500 per image), for budget checks before a call."""
    chars = len(req.system) + sum(
        len(p.text) for m in req.messages for p in m.parts if isinstance(p, TextPart)
    )
    images = sum(1 for m in req.messages for p in m.parts if not isinstance(p, TextPart))
    return chars // 4 + images * 1500


@dataclass
class UsageMeter:
    """Accumulates one job's usage. With a limit, refuses calls that could take the job past it."""

    limit: int | None = None
    usage: Usage = field(default_factory=Usage)
    calls: int = 0

    @classmethod
    def from_settings(cls, settings: Settings) -> UsageMeter:
        return cls(limit=settings.max_build_tokens)

    @property
    def used(self) -> int:
        return self.usage.total

    @property
    def remaining(self) -> int | None:
        return None if self.limit is None else max(self.limit - self.used, 0)

    def ensure_room(self, needed: int) -> None:
        """Raise BudgetExceeded if `needed` more tokens would pass the limit."""
        if self.limit is not None and self.used + needed > self.limit:
            raise BudgetExceeded(self.used, needed, self.limit)

    def add(self, usage: Usage) -> None:
        """Record a finished call. Raises BudgetExceeded once the total has passed the limit."""
        self.usage.add(usage)
        self.calls += 1
        if self.limit is not None and self.used > self.limit:
            raise BudgetExceeded(self.used, 0, self.limit)


class MeteredProvider:
    """Wraps a provider so every call is checked against and recorded in a job's UsageMeter.

    Before a call it needs room for the estimated input plus the request's `max_tokens` (a ceiling, so a job
    pauses a little early rather than overshooting).
    """

    def __init__(self, inner: LLMProvider, meter: UsageMeter) -> None:
        self.inner = inner
        self.meter = meter
        self.name: str = inner.name
        self.display_name: str = inner.display_name
        self.capabilities: Capabilities = inner.capabilities
        self.models: dict[ModelRole, str] = inner.models

    async def complete(self, req: CompletionRequest) -> CompletionResult:
        self.meter.ensure_room(estimate_input_tokens(req) + req.max_tokens)
        result = await self.inner.complete(req)
        self.meter.add(result.usage)
        return result

    async def stream(self, req: CompletionRequest) -> AsyncIterator[StreamEvent]:
        self.meter.ensure_room(estimate_input_tokens(req) + req.max_tokens)
        async for event in self.inner.stream(req):
            if event.kind == "done" and event.usage is not None:
                self.meter.add(event.usage)
            yield event
