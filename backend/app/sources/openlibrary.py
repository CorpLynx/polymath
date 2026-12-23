"""Open Library: book metadata, ISBNs and Internet Archive lending. `ebook_access` decides the badge:
borrowable books are Borrow, public scans are free, everything else is Buy (linked, never fetched).
"""

from __future__ import annotations

from typing import Any

import httpx

from app.schemas.course_package import SourceAccess
from app.sources.base import SEARCH_TTL, Cache, SourceCandidate, SourceQuery
from app.sources.cache import fetch_cached, guarded

SEARCH_URL = "https://openlibrary.org/search.json"
WORK_URL = "https://openlibrary.org{key}"
FIELDS = (
    "key,title,subtitle,author_name,first_publish_year,ebook_access,edition_count,language,isbn,ia,"
    "lending_edition_s"
)

# ISO 639-1 (the query's language) -> MARC codes Open Library uses.
MARC_LANGUAGES = {
    "en": "eng",
    "es": "spa",
    "fr": "fre",
    "de": "ger",
    "it": "ita",
    "pt": "por",
    "la": "lat",
    "el": "gre",
    "nl": "dut",
    "ru": "rus",
    "ja": "jpn",
    "zh": "chi",
    "ar": "ara",
    "ko": "kor",
    "pl": "pol",
    "sv": "swe",
}


def access_for(ebook_access: str | None) -> SourceAccess:
    if ebook_access in ("borrowable", "lendable"):
        return "borrow"
    if ebook_access == "public":
        return "freeFullText"
    return "buy"


class OpenLibraryAdapter:
    name: str = "openlibrary"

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
            params={
                "q": query.topic,
                "fields": FIELDS,
                "limit": max(1, query.max_results),
                "lang": query.language,
            },
            reduce=lambda d: d["docs"],
        )
        docs = [d for d in data or [] if str(d.get("key", "")).startswith("/works/") and d.get("title")]
        return [self._candidate(doc, query.language) for doc in docs[: query.max_results]]

    def _candidate(self, doc: dict[str, Any], language: str) -> SourceCandidate:
        work_id = doc["key"].rsplit("/", 1)[-1]
        ebook_access = doc.get("ebook_access")
        marc = MARC_LANGUAGES.get(language)
        extra: dict[str, Any] = {
            "ebook_access": ebook_access,
            "edition_count": doc.get("edition_count"),
            "isbn": (doc.get("isbn") or [])[:5],
            "subtitle": doc.get("subtitle"),
            "lending_edition": doc.get("lending_edition_s"),
            "ia": (doc.get("ia") or [None])[0],
        }
        return SourceCandidate(
            id=f"openlibrary:{work_id}",
            adapter=self.name,
            provider="openlibrary",
            kind="book",
            title=doc["title"],
            authors=list(dict.fromkeys(doc.get("author_name") or []))[:6],
            url=WORK_URL.format(key=doc["key"]),
            access=access_for(ebook_access),
            license=None,  # Open Library doesn't report licenses; nothing is stored either way
            language=language if marc and marc in (doc.get("language") or []) else None,
            year=doc.get("first_publish_year"),
            extra={k: v for k, v in extra.items() if v not in (None, [], "")},
        )
