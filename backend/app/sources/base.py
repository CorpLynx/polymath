"""Source adapters: find candidate sources for a course from legal, credible providers.

Each adapter turns a `SourceQuery` into `SourceCandidate`s. Adapters never download copyrighted text; they
return metadata and links. Responses are cached through `Cache` (24 hours for searches, 30 days for metadata)
to stay within free quotas. `verify` checks a candidate before it enters a course, and `denylist` rejects
shadow libraries.
"""

# Pydantic copies field defaults per instance, so mutable defaults on models are safe; locators use en dashes.
# ruff: noqa: RUF012, RUF003

from __future__ import annotations

from typing import Any, Literal, Protocol

import httpx

from app.schemas.base import APIModel
from app.schemas.course_package import Level, SourceAccess, SourceKind, SourceProvider

SEARCH_TTL = 24 * 3600
METADATA_TTL = 30 * 24 * 3600


class SectionLink(APIModel):
    locator: str  # as used in sourceRefs and citations: "§2.3", "ch. 4", "12:30–18:05"
    title: str | None = None
    url: str | None = None


class SourceCandidate(APIModel):
    """A possible source, before verification and ranking."""

    id: str  # stable and unique: "<adapter>:<provider's own id>", e.g. "openstax:chemistry-2e"
    adapter: str
    provider: SourceProvider
    kind: SourceKind
    title: str
    authors: list[str] = []
    url: str
    access: SourceAccess
    license: str | None = None
    description: str = ""
    language: str | None = None
    year: int | None = None
    sections: list[SectionLink] = []
    # Video details (YouTube).
    duration_seconds: int | None = None
    embeddable: bool | None = None
    has_captions: bool | None = None
    channel: str | None = None
    # Anything adapter-specific that ranking may use (edition, ISBN, subjects, citation count...).
    extra: dict[str, Any] = {}


class SourceQuery(APIModel):
    topic: str
    terms: list[str] = []  # objective-level search terms from the curriculum map
    level: Level = "beginner"
    language: str = "en"
    formats: list[Literal["read", "watch", "practice", "project"]] = []
    max_results: int = 10


class Cache(Protocol):
    async def get(self, key: str) -> Any | None: ...

    async def set(self, key: str, value: Any, ttl_seconds: int) -> None: ...


class SourceAdapter(Protocol):
    name: str

    async def search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]: ...


class VerificationResult(APIModel):
    ok: bool
    reason: str | None = None  # why it was rejected, in plain words
    final_url: str | None = None
    title: str | None = None
    status: Literal[
        "ok",
        "denied",
        "unreachable",
        "not_found",
        "paywalled",
        "title_mismatch",
        "not_embeddable",
        "too_short",
        "too_long",
        "no_captions",
    ] = "ok"
