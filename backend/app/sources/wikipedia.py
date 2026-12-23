"""Wikipedia and Wikibooks through the MediaWiki API (`generator=search` with intro extracts). Wikipedia is
for orientation and definitions, never the core text. Wikibooks results are grouped by book: a hit on
`General Chemistry/Units` becomes the book `General Chemistry` with that page as a section.
Both are CC BY-SA 4.0; the contract has no Wikibooks provider, so Wikibooks uses `wikipedia` (same foundation
and license) with its own adapter name and ids.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import httpx

from app.schemas.course_package import SourceKind
from app.sources.base import SEARCH_TTL, Cache, SectionLink, SourceCandidate, SourceQuery
from app.sources.cache import fetch_cached, guarded

API_URL = "https://{language}.{site}.org/w/api.php"
PAGE_URL = "https://{language}.{site}.org/wiki/{title}"
LICENSE = "CC BY-SA 4.0"

_LANGUAGE = re.compile(r"^[a-z]{2,3}$")


def _page_url(language: str, site: str, title: str) -> str:
    return PAGE_URL.format(language=language, site=site, title=quote(title.replace(" ", "_"), safe="/:()',"))


def _reduce(data: dict[str, Any]) -> list[dict[str, Any]]:
    pages = (data.get("query") or {}).get("pages") or []  # no "query" when nothing matched
    pages = sorted((p for p in pages if not p.get("missing")), key=lambda p: p.get("index", 0))
    return [
        {
            "title": p["title"],
            "url": p.get("canonicalurl") or p.get("fullurl"),
            "extract": (p.get("extract") or "").strip(),
            "language": p.get("pagelanguage"),
            "pageid": p.get("pageid"),
            "length": p.get("length"),
            "touched": p.get("touched"),
        }
        for p in pages
    ]


class MediaWikiAdapter:
    """Search one MediaWiki site (`wikipedia` or `wikibooks`) in the query's language."""

    def __init__(self, site: str, kind: SourceKind) -> None:
        self.name = site
        self.site = site
        self.kind = kind

    async def search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        return await guarded(self.name, self._search(query, http, cache))

    async def _search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        language = query.language if _LANGUAGE.match(query.language) else "en"
        books = self.site == "wikibooks"
        limit = max(1, query.max_results) * (3 if books else 1)  # several hits often belong to one book
        pages = await fetch_cached(
            http,
            cache,
            API_URL.format(language=language, site=self.site),
            adapter=self.name,
            ttl_seconds=SEARCH_TTL,
            params={
                "action": "query",
                "format": "json",
                "formatversion": 2,
                "generator": "search",
                "gsrsearch": " ".join([query.topic, *query.terms[:3]]),
                "gsrlimit": min(limit, 50),
                "gsrnamespace": 0,
                "prop": "info|extracts",
                "inprop": "url",
                "exintro": 1,
                "explaintext": 1,
                "exsentences": 2,
                "exlimit": "max",
            },
            reduce=_reduce,
        )
        if not pages:
            return []
        found = self._books(pages, language) if books else [self._article(p, language) for p in pages]
        return found[: query.max_results]

    def _article(self, page: dict[str, Any], language: str) -> SourceCandidate:
        return SourceCandidate(
            id=f"{self.name}:{language}:{page['title'].replace(' ', '_')}",
            adapter=self.name,
            provider="wikipedia",
            kind=self.kind,
            title=page["title"],
            url=page["url"] or _page_url(language, self.site, page["title"]),
            access="freeFullText",
            license=LICENSE,
            description=page["extract"][:600],
            language=page["language"] or language,
            extra={k: page[k] for k in ("pageid", "length", "touched") if page[k] is not None},
        )

    def _books(self, pages: list[dict[str, Any]], language: str) -> list[SourceCandidate]:
        roots: dict[str, SourceCandidate] = {}
        unknown = {"url": None, "extract": "", "pageid": None, "length": None, "touched": None}
        for page in pages:
            root, _, chapter = page["title"].partition("/")
            if not chapter:
                found = self._article(page, language)
                if root in roots:  # the book's own page came after one of its chapters
                    found.sections = roots[root].sections
                roots[root] = found
                continue
            if root not in roots:
                roots[root] = self._article({**page, **unknown, "title": root}, language)
            roots[root].sections.append(SectionLink(locator=chapter, title=chapter, url=page["url"]))
        return list(roots.values())


def wikipedia_adapter() -> MediaWikiAdapter:
    return MediaWikiAdapter("wikipedia", "article")


def wikibooks_adapter() -> MediaWikiAdapter:
    return MediaWikiAdapter("wikibooks", "textbook")
