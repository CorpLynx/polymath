"""Mock-mode provider: no network, no key, no cost, deterministic.

Output comes from `app.providers.fake_fixtures` by prompt name. Tests can queue outputs per prompt in `script`
(a dict or str is returned as the reply, a CompletionResult as is, an exception is raised), which take
precedence over the fixtures.
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field, replace
from typing import Any

from app.providers import fake_fixtures
from app.providers.base import (
    CompletionRequest,
    CompletionResult,
    ProviderUnavailable,
    StreamEvent,
    Usage,
)
from app.providers.usage import estimate_input_tokens, log_model_call
from app.schemas.providers import Capabilities, ModelRole

STREAM_CHUNK_WORDS = 4


@dataclass
class FakeProvider:
    name: str = "fake"
    display_name: str = "Fake (mock mode)"
    models: dict[ModelRole, str] = field(
        default_factory=lambda: {
            "planner": "fake-planner",
            "writer": "fake-writer",
            "fast": "fake-fast",
            "vision": "fake-vision",
        }
    )
    capabilities: Capabilities = field(
        default_factory=lambda: Capabilities(
            vision=True, web_search=True, json_schema=True, tools=True, streaming=True, max_context=200_000
        )
    )
    script: dict[str, list[Any]] = field(default_factory=dict)
    calls: list[CompletionRequest] = field(default_factory=list)

    async def complete(self, req: CompletionRequest) -> CompletionResult:
        start = time.perf_counter()
        self.calls.append(req)
        model = self.models[req.role]
        try:
            output = self._output(req)
        except Exception as exc:
            log_model_call(req, provider=self.name, model=model, latency_ms=0, status=type(exc).__name__)
            raise
        if isinstance(output, CompletionResult):
            result = replace(output, provider=self.name, model=model)
        else:
            text = output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)
            data = output if req.response_schema is not None and isinstance(output, dict) else None
            usage = Usage(input_tokens=estimate_input_tokens(req), output_tokens=max(1, len(text) // 4))
            result = CompletionResult(text, data, usage, self.name, model, stop_reason="end_turn")
        log_model_call(
            req,
            provider=self.name,
            model=model,
            latency_ms=(time.perf_counter() - start) * 1000,
            usage=result.usage,
            stop_reason=result.stop_reason,
        )
        return result

    async def stream(self, req: CompletionRequest) -> AsyncIterator[StreamEvent]:
        result = await self.complete(req)
        words = result.text.split(" ")
        for i in range(0, len(words), STREAM_CHUNK_WORDS):
            chunk = " ".join(words[i : i + STREAM_CHUNK_WORDS])
            yield StreamEvent("delta", text=chunk if i == 0 else " " + chunk)
        yield StreamEvent("done", usage=result.usage)

    def _output(self, req: CompletionRequest) -> Any:
        queued = self.script.get(req.prompt_name)
        if queued:
            output = queued.pop(0)
            if isinstance(output, BaseException):
                raise output
            return output
        output = fake_fixtures.output_for(req)
        if output is not None:
            return output
        if req.response_schema is None:
            return "This is a mock reply from the FakeProvider."
        raise ProviderUnavailable(f"FakeProvider has no fixture for prompt {req.prompt_name!r}")
