"""LibreTexts: open textbooks across the sciences and humanities, found through the LibreCommons catalog
search (`/api/v1/search/books-v2`). The top books get chapters and sections from their Commons table of
contents.
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx

from app.sources.base import METADATA_TTL, SEARCH_TTL, Cache, SectionLink, SourceCandidate, SourceQuery
from app.sources.cache import fetch_cached, guarded

SEARCH_URL = "https://commons.libretexts.org/api/v1/search/books-v2"
TOC_URL = "https://commons.libretexts.org/api/v1/commons/book/{book_id}/toc"
TOC_BOOKS = 3

# LibreTexts license codes (Conductor's `license` field and `license:` page tags).
LICENSES = {
    "ccby": "CC BY",
    "ccbysa": "CC BY-SA",
    "ccbync": "CC BY-NC",
    "ccbyncsa": "CC BY-NC-SA",
    "ccbynd": "CC BY-ND",
    "ccbyncnd": "CC BY-NC-ND",
    "publicdomain": "Public domain",
    "gnu": "GNU GPL",
    "gnufdl": "GNU FDL",
    "gnudsl": "GNU Design Science License",
    "ck12": "CK-12 License",
    "arr": "All rights reserved (free to read on LibreTexts)",
}
_NUMBERED = re.compile(r"^\s*(\d+(?:\.\d+)*)\s*:?\s+(.+)$")


def _license(book: dict[str, Any]) -> str | None:
    tags = [t for t in book.get("libraryTags") or [] if isinstance(t, str)]
    code = book.get("license") or next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), "")
    name = LICENSES.get(code)
    if name is None:
        return None
    version = next((t.split(":", 1)[1] for t in tags if t.startswith("licenseversion:")), "")
    if name.startswith("CC") and len(version) == 2 and version.isdigit():
        return f"{name} {version[0]}.{version[1]}"
    return name


def _language(book: dict[str, Any]) -> str:
    return "es" if book.get("library") == "espanol" else "en"  # every other library is English


def _reduce_toc(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Chapters ("ch. 2") and numbered sections ("§2.1") from a Commons table of contents."""
    found: list[dict[str, Any]] = []

    def walk(node: dict[str, Any]) -> None:
        for child in node.get("children") or []:
            match = _NUMBERED.match(child.get("title") or "")
            if match and child.get("url"):
                number, title = match.groups()
                locator = f"§{number}" if "." in number else f"ch. {number}"
                found.append({"locator": locator, "title": title.strip(), "url": child["url"]})
            walk(child)

    walk(data["toc"])
    return found


class LibreTextsAdapter:
    name: str = "libretexts"

    async def search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        return await guarded(self.name, self._search(query, http, cache))

    async def _search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        data = await fetch_cached(
            http,
            cache,
            SEARCH_URL,
            adapter=self.name,
            ttl_seconds=SEARCH_TTL,
            params={"searchQuery": query.topic, "limit": max(1, query.max_results)},
            reduce=lambda d: d["results"],
        )
        books = [
            b
            for b in data or []
            if b.get("bookID") and (b.get("links") or {}).get("online") and _language(b) == query.language
        ][: query.max_results]
        tocs = await asyncio.gather(*(self._toc(http, cache, b["bookID"]) for b in books[:TOC_BOOKS]))
        return [self._candidate(b, tocs[i] if i < len(tocs) else []) for i, b in enumerate(books)]

    async def _toc(self, http: httpx.AsyncClient, cache: Cache, book_id: str) -> list[SectionLink]:
        sections = await fetch_cached(
            http,
            cache,
            TOC_URL.format(book_id=book_id),
            adapter=self.name,
            ttl_seconds=METADATA_TTL,
            reduce=_reduce_toc,
        )
        return [SectionLink.model_validate(s) for s in sections or []]

    def _candidate(self, book: dict[str, Any], sections: list[SectionLink]) -> SourceCandidate:
        author = (book.get("author") or "").strip()
        library = book.get("library") or ""
        return SourceCandidate(
            id=f"libretexts:{book['bookID']}",
            adapter=self.name,
            provider="libretexts",
            kind="textbook",
            title=book["title"],
            authors=[author] if author else [],
            url=book["links"]["online"],
            access="freeFullText",
            license=_license(book),
            description=(book.get("summary") or "").strip()[:600],
            language=_language(book),
            sections=sections,
            extra={
                k: v
                for k, v in {
                    "library": library,
                    "subject": book.get("subject"),
                    "affiliation": (book.get("affiliation") or "").strip(),
                    "rating": book.get("rating"),
                    "last_updated": book.get("lastUpdated"),
                }.items()
                if v
            },
        )
