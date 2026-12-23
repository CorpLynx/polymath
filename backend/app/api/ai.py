"""Shared plumbing for endpoints that call a model directly: provider choice and error mapping.

Provider errors become problem responses with fixed, safe wording. Nothing a model or provider wrote reaches
the client except a validated structured output.
"""

from __future__ import annotations

import logging
import math

from fastapi import Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.errors import ProblemError
from app.jobs import record_usage
from app.pipeline.context import RecordingProvider
from app.providers.base import (
    BudgetExceeded,
    CapabilityMissing,
    CompletionRequest,
    ProviderUnavailable,
    StructuredOutputInvalid,
)
from app.providers.registry import ProviderRegistry, ProviderRouter
from app.providers.structured import Check, complete_structured

log = logging.getLogger("polymath.ai")

CAPABILITY_WORDS = {"vision": "look at images", "web_search": "search the web", "tools": "use tools"}


def provider_for(request: Request, preferred: str | None) -> ProviderRouter:
    """The app's preferred provider if configured (else the default), followed by the fallback chain."""
    registry: ProviderRegistry = request.app.state.providers
    router = registry.router(preferred)
    if router is None:
        raise ProblemError("provider_unavailable", 503, "No AI provider is configured on this server.")
    return router


async def structured_call[T: BaseModel](
    router: ProviderRouter,
    req: CompletionRequest,
    schema: type[T],
    *,
    check: Check[T] | None = None,
    usage_to: async_sessionmaker[AsyncSession] | None = None,
) -> T:
    """`complete_structured` with every provider failure mapped to its problem type. ModelRefused passes
    through, because what a refusal means depends on the endpoint. With `usage_to`, every model call
    (repairs and failed ones too) is stored for the usage report."""
    recorder = RecordingProvider(router, None)
    try:
        parsed, _ = await complete_structured(recorder, req, schema, check=check)
    except CapabilityMissing as exc:
        words = CAPABILITY_WORDS.get(exc.capability, f"provide {exc.capability}")
        raise ProblemError(
            "capability_missing",
            422,
            f"{router.display_name} can't {words}, which this needs. Choose another provider in Settings.",
        ) from exc
    except ProviderUnavailable as exc:
        retry = math.ceil(exc.retry_after) if exc.retry_after is not None else None
        raise ProblemError(
            "provider_unavailable",
            503,
            "The AI provider isn't responding right now. Try again in a moment.",
            retry_after=retry,
        ) from exc
    except StructuredOutputInvalid as exc:
        log.warning(
            "structured_output_invalid", extra={"prompt_name": req.prompt_name, "errors": len(exc.errors)}
        )
        raise ProblemError(
            "provider_unavailable", 503, "The AI provider sent an answer the server couldn't use. Try again."
        ) from exc
    except BudgetExceeded as exc:
        raise ProblemError("budget_exceeded", 409, "This would pass the server's token budget.") from exc
    finally:
        if usage_to is not None:
            await record_usage(usage_to, recorder.take())
    return parsed
