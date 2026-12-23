"""Provider interface. Pipeline code asks for a model role; providers.yaml maps roles to concrete models.

Every model call goes through `LLMProvider.complete` or `LLMProvider.stream`. Structured output is requested with
`response_schema` and always validated by `app.providers.structured.complete_structured` (one repair call on
failure). Providers raise only the errors below, never raw SDK or HTTP errors.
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


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class CompletionRequest:
    role: ModelRole
    system: str
    messages: list[Message]
    response_schema: type[BaseModel] | None = None
    tools: list[ToolSpec] = field(default_factory=list)
    web_search: bool = False
    max_tokens: int = 4096
    temperature: float = 0.4
    # Which prompt this call uses (e.g. "intake_turn"); FakeProvider picks its fixture by it and logs record it.
    prompt_name: str = ""
    prompt_version: str = ""


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, other: Usage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass
class CompletionResult:
    text: str  # free text, or the JSON the model produced for a response_schema
    data: dict[str, Any] | None  # parsed JSON object when a response_schema was requested
    usage: Usage
    provider: str
    model: str


@dataclass
class StreamEvent:
    kind: Literal["delta", "done"]
    text: str = ""
    usage: Usage | None = None


class ProviderUnavailable(Exception):  # noqa: N818  # maps to problem type provider_unavailable (503)
    """The provider failed after retries (and any fallbacks). The message is safe to log, not to show."""


class CapabilityMissing(Exception):  # noqa: N818  # maps to capability_missing (422)
    def __init__(self, capability: str, provider: str) -> None:
        super().__init__(f"{provider} lacks {capability}")
        self.capability = capability
        self.provider = provider


class StructuredOutputInvalid(Exception):  # noqa: N818
    """The model's output didn't match the schema, even after one repair call."""

    def __init__(self, errors: str) -> None:
        super().__init__(errors)
        self.errors = errors


class LLMProvider(Protocol):
    name: str
    display_name: str
    capabilities: Capabilities
    models: dict[ModelRole, str]

    async def complete(self, req: CompletionRequest) -> CompletionResult: ...

    def stream(self, req: CompletionRequest) -> AsyncIterator[StreamEvent]: ...
