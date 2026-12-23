"""Per-token rate limits for AI endpoints: an in-process sliding window (one API process, no shared store)."""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request

from app.errors import ProblemError
from app.security import CurrentToken, Principal


class SlidingWindowLimiter:
    """At most `limit` hits per key within any `window` seconds."""

    def __init__(self, limit: int, window: float = 60.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.limit = limit
        self.window = window
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}

    def hit(self, key: str) -> float | None:
        """Record a hit and return None, or return the seconds to wait when the key is over its limit."""
        now = self._clock()
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            return hits[0] + self.window - now
        hits.append(now)
        return None

    def __len__(self) -> int:
        return len(self._hits)

    def prune(self) -> None:
        """Forget keys with no hits in the window."""
        cutoff = self._clock() - self.window
        for key in [k for k, hits in self._hits.items() if not hits or hits[-1] <= cutoff]:
            del self._hits[key]


async def ai_rate_limit(request: Request, principal: CurrentToken) -> Principal:
    """Dependency for AI endpoints: authenticates, then counts the call against the token's AI budget."""
    limiter: SlidingWindowLimiter = request.app.state.ai_limiter
    wait = limiter.hit(f"ai:{principal.token_id}")
    if wait is not None:
        retry_after = max(1, math.ceil(wait))
        raise ProblemError(
            "rate_limited",
            429,
            f"Too many AI requests from this device. Try again in {retry_after} seconds.",
            retry_after=retry_after,
        )
    if len(limiter) > 1000:
        limiter.prune()
    return principal


AIRateLimited = Annotated[Principal, Depends(ai_rate_limit)]
