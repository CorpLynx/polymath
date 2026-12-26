"""What every pipeline stage gets (`BuildContext`) and returns (`StageResult`).

A stage is `async def run(ctx: BuildContext) -> StageResult`. It reads earlier stages' saved outputs from
`ctx.outputs`, makes its model calls through `ctx.structured` (which validates, repairs once, and records the
prompt version and model for `buildReport.stages`), and returns a JSON-able output that the runner saves. A
stage must be safe to run again from the start: the runner retries a failed stage once and resumes a build
from the first stage without saved output.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.db import ModelUsage
from app.pipeline import prompts
from app.pipeline.calls import CallStore, MemoryCallStore, call_key
from app.providers.base import CompletionRequest, CompletionResult, LLMProvider, StreamEvent, Usage
from app.providers.structured import Check, complete_structured
from app.providers.usage import UsageMeter
from app.schemas.course_package import StageRecord
from app.schemas.intake import Brief
from app.schemas.jobs import StageName
from app.schemas.providers import Capabilities, ModelRole
from app.sources.base import Cache, SourceAdapter


class StageError(Exception):
    """A stage couldn't produce usable output. The message is shown to the learner, so it must be plain and
    must never carry model or provider text."""


@dataclass
class StageResult:
    output: Any  # JSON-able (camelCase dicts); saved and read back by later stages
    message: str | None = None  # shown with the finished stage
    warnings: list[str] = field(default_factory=list)  # each becomes a `warning` event and a buildReport line


class RecordingProvider:
    """Wraps the job's provider and keeps one ModelUsage row per call, for GET /v1/admin/usage."""

    def __init__(self, inner: LLMProvider, job_id: str | None) -> None:
        self.inner = inner
        self.job_id = job_id
        self.rows: list[ModelUsage] = []
        self.name: str = inner.name
        self.display_name: str = inner.display_name
        self.capabilities: Capabilities = inner.capabilities
        self.models: dict[ModelRole, str] = inner.models

    def _record(
        self, req: CompletionRequest, provider: str, model: str, usage: Usage, reply_chars: int
    ) -> None:
        self.rows.append(
            ModelUsage(
                job_id=self.job_id,
                provider=provider,
                model=model,
                prompt_name=req.prompt_name,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_tokens=usage.cache_read_tokens,
                cache_write_tokens=usage.cache_write_tokens,
                web_search_requests=usage.web_search_requests,
                stage=req.stage,
                round=req.round,
                attempt=req.attempt,
                reply_chars=reply_chars,
                batch=False,
                problem_categories=list(req.problems) or None,
            )
        )

    async def complete(self, req: CompletionRequest) -> CompletionResult:
        result = await self.inner.complete(req)
        self._record(req, result.provider, result.model, result.usage, len(result.text))
        return result

    async def stream(self, req: CompletionRequest) -> AsyncIterator[StreamEvent]:
        chars = 0
        async for event in self.inner.stream(req):
            chars += len(event.text)
            if event.kind == "done" and event.usage is not None:
                self._record(req, self.name, self.models.get(req.role, ""), event.usage, chars)
            yield event

    def take(self) -> list[ModelUsage]:
        rows, self.rows = self.rows, []
        return rows


@dataclass
class BuildContext:
    job_id: str
    brief: Brief
    provider: LLMProvider  # metered: every call counts toward the build's token budget
    meter: UsageMeter
    http: httpx.AsyncClient
    cache: Cache
    settings: Settings
    adapters: Sequence[SourceAdapter]
    # False for mock builds: fixed sources are trusted and nothing is fetched.
    verify_links: bool = True
    today: date = field(default_factory=date.today)
    outputs: dict[str, Any] = field(default_factory=dict)  # stage name -> saved output
    records: list[StageRecord] = field(default_factory=list)  # every finished stage's records so far
    warnings: list[str] = field(default_factory=list)  # every finished stage's warnings so far
    stage: StageName = "brief"
    round: int = 0  # the critic round while the critic stage runs (review plus its rewrites), else 0
    # Progress text while a stage runs ("Writing lesson 2 of 5"); set by the runner.
    report: Callable[[str], Awaitable[None]] | None = None
    stage_records: list[StageRecord] = field(default_factory=list)  # the current stage's calls
    # Seconds the other lessons of a module wait for the first one, so they read its cached prompt prefix
    # (0 for mock builds and tests).
    cache_warmup_seconds: float = 0.0
    # Validated replies of the running stage, reused when it's retried (a database store for worker builds).
    calls: CallStore = field(default_factory=MemoryCallStore)
    # Eval runs only: every critic review's issues, with their text. None in real builds, so learner jobs
    # keep counts only (CriticOutput.round_stats).
    review_log: list[dict[str, Any]] | None = None

    def output[T: BaseModel](self, stage: StageName, model: type[T]) -> T:
        if stage not in self.outputs:
            raise StageError(f"The {stage.replace('_', ' ')} step has no saved result.")
        return model.model_validate(self.outputs[stage])

    async def say(self, message: str) -> None:
        if self.report is not None:
            await self.report(message)

    async def structured[T: BaseModel](
        self,
        prompt_name: str,
        values: dict[str, Any],
        schema: type[T],
        *,
        check: Check[T] | None = None,
        web_search: bool = False,
    ) -> T:
        """One validated model call with a versioned prompt (repaired once on a bad reply). When this stage
        already made the same call before a retry or a restart, its saved reply is used instead."""
        prompt = prompts.load(prompt_name)
        req = replace(prompt.request(values, web_search=web_search), stage=self.stage, round=self.round)
        key = call_key(req, self.provider.name, self.provider.models.get(req.role, ""))
        saved = await self.calls.get(self.stage, key)
        if saved is not None:
            try:
                parsed = schema.model_validate(saved["output"])
                record = StageRecord.model_validate(saved["record"])
            except (KeyError, TypeError, ValidationError):
                saved = None  # saved by an older version of the schema: make the call again
        if saved is None:
            parsed, result = await complete_structured(self.provider, req, schema, check=check)
            record = StageRecord(
                stage=self.stage,
                prompt_version=f"{prompt_name}@{prompt.version}",
                provider=result.provider,
                model=result.model,
            )
            output = parsed.model_dump(mode="json", by_alias=True)
            await self.calls.put(
                self.stage, key, {"output": output, "record": record.model_dump(mode="json")}
            )
        if record not in self.stage_records:
            self.stage_records.append(record)
        return parsed
