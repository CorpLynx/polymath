"""Provider interface. Pipeline code asks for a model role; providers.yaml maps roles to concrete models.

Every model call goes through `LLMProvider.complete` or `LLMProvider.stream`. Structured output is requested
with `response_schema` and always validated by `app.providers.structured.complete_structured` (one repair call
on failure). Providers raise only the errors below, never raw SDK or HTTP errors.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from app.schemas.providers import Capabilities, ModelRole


@dataclass
class TextPart:
    text: str
    type: Literal["text"] = "text"
    # Cache the request up to and including this part (a prompt's `@cache` line). Providers without prompt
    # caching ignore it.
    cache: bool = False


@dataclass
class ImagePart:
    data: bytes
    media_type: str  # image/jpeg, image/png
    type: Literal["image"] = "image"


@dataclass
class Message:
    role: Literal["user", "assistant"]
    parts: list[TextPart | ImagePart]

    @classmethod
    def user(cls, text: str) -> Message:
        return cls("user", [TextPart(text)])

    @classmethod
    def assistant(cls, text: str) -> Message:
        return cls("assistant", [TextPart(text)])

    @property
    def text(self) -> str:
        return "".join(p.text for p in self.parts if isinstance(p, TextPart))


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


# "repair" follows a reply that failed validation; "cutoff_retry" asks again after a reply hit max_tokens.
type CallAttempt = Literal["first", "repair", "cutoff_retry"]


@dataclass
class CompletionRequest:
    role: ModelRole
    system: str
    messages: list[Message]
    response_schema: type[BaseModel] | None = None
    tools: list[ToolSpec] = field(default_factory=list)
    web_search: bool = False
    max_tokens: int = 4096
    # A hint: providers whose API no longer takes sampling parameters (Claude since API 2026-10-21) ignore it.
    temperature: float = 0.4
    # Which prompt this call uses (e.g. "intake_turn"). FakeProvider picks its fixture by it; logs record it.
    prompt_name: str = ""
    prompt_version: str = ""
    # The structured values the prompt was rendered from. Never sent to a model; FakeProvider generators read
    # them so mock output can depend on the input.
    inputs: dict[str, Any] = field(default_factory=dict)
    # Where the call sits, for its model_usage row (cost per stage and round). Never sent to a model.
    stage: str = ""
    round: int = 0  # the critic round, 0 outside the critic stage
    attempt: CallAttempt = "first"
    # For repairs: the kinds of problem that caused them, with ids, numbers and quoted text removed.
    problems: tuple[str, ...] = ()


@dataclass
class Usage:
    input_tokens: int = 0  # uncached input
    output_tokens: int = 0  # includes thinking
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    web_search_requests: int = 0

    def add(self, other: Usage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_write_tokens += other.cache_write_tokens
        self.web_search_requests += other.web_search_requests

    @property
    def total_input(self) -> int:
        """Every input token the model read, cached or not."""
        return self.input_tokens + self.cache_read_tokens + self.cache_write_tokens

    @property
    def total(self) -> int:
        return self.total_input + self.output_tokens


@dataclass
class CompletionResult:
    text: str  # free text, or the JSON the model produced for a response_schema
    data: dict[str, Any] | None  # parsed JSON object when a response_schema was requested
    usage: Usage
    provider: str
    model: str
    stop_reason: str = ""  # end_turn, max_tokens, refusal, ... (provider's own words, for logs)
    tool_calls: list[ToolCall] = field(default_factory=list)


@dataclass
class StreamEvent:
    kind: Literal["delta", "done"]
    text: str = ""
    usage: Usage | None = None


class ProviderUnavailable(Exception):  # maps to problem type provider_unavailable (503)
    """The provider failed after retries (and any fallbacks). The message is safe to log, not to show."""

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after  # seconds, when the provider said how long to wait


class CapabilityMissing(Exception):  # maps to capability_missing (422)
    def __init__(self, capability: str, provider: str) -> None:
        super().__init__(f"{provider} lacks {capability}")
        self.capability = capability
        self.provider = provider


class StructuredOutputInvalid(Exception):
    """The model's output didn't match the schema, even after one repair call."""

    def __init__(self, errors: str) -> None:
        super().__init__(errors)
        self.errors = errors


class ModelRefused(Exception):
    """The model declined to answer (Claude's `refusal` stop reason). Repairing it is pointless."""


class BudgetExceeded(Exception):  # maps to budget_exceeded (409); the job pauses with status needs_input
    def __init__(self, used: int, needed: int, limit: int) -> None:
        super().__init__(f"token budget: {used} used + {needed} needed > {limit}")
        self.used = used
        self.needed = needed
        self.limit = limit


class LLMProvider(Protocol):
    name: str
    display_name: str
    capabilities: Capabilities
    models: dict[ModelRole, str]

    async def complete(self, req: CompletionRequest) -> CompletionResult: ...

    def stream(self, req: CompletionRequest) -> AsyncIterator[StreamEvent]: ...


def missing_capability(capabilities: Capabilities, req: CompletionRequest) -> str | None:
    """The capability this request needs and the provider lacks (vision, web_search, tools), if any."""
    if not capabilities.vision and any(isinstance(p, ImagePart) for m in req.messages for p in m.parts):
        return "vision"
    if req.web_search and not capabilities.web_search:
        return "web_search"
    if req.tools and not capabilities.tools:
        return "tools"
    return None
