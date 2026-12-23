"""Project Gutenberg through Gutendex (https://gutendex.com): public domain books, including Latin and Greek
texts. Results aren't filtered by language, because a course taught in English often wants the original Latin
or French. Only books Gutendex marks as not under copyright get a license, so only they may be excerpted.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from app.sources.base import SEARCH_TTL, Cache, SourceCandidate, SourceQuery
from app.sources.cache import fetch_cached, guarded

SEARCH_URL = "https://gutendex.com/books/"
BOOK_URL = "https://www.gutenberg.org/ebooks/{id}"
PUBLIC_DOMAIN = "Public domain in the USA"

_PARENTHESES = re.compile(r"\s*\([^)]*\)")


def display_name(name: str) -> str:
    """Gutenberg's "Last, First" order to "First Last": "Caesar, Julius" -> "Julius Caesar"."""
    parts = [p.strip() for p in _PARENTHESES.sub("", name).split(",")]
    if len(parts) < 2 or not parts[1]:
        return parts[0]
    suffix = ", ".join(p for p in parts[2:] if p)
    return f"{parts[1]} {parts[0]}" + (f", {suffix}" if suffix else "")


class GutendexAdapter:
    name: str = "gutenberg"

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
            params={"search": query.topic},
            reduce=lambda d: d["results"],
        )
        books = [b for b in data or [] if b.get("media_type") == "Text" and b.get("id") and b.get("title")]
        return [self._candidate(book) for book in books[: query.max_results]]

    def _candidate(self, book: dict[str, Any]) -> SourceCandidate:
        formats: dict[str, str] = book.get("formats") or {}
        text_url = next((u for t, u in formats.items() if t.startswith("text/plain") and "utf-8" in t), None)
        extra: dict[str, Any] = {
            "download_count": book.get("download_count"),
            "subjects": (book.get("subjects") or [])[:8],
            "bookshelves": (book.get("bookshelves") or [])[:5],
            "translators": [display_name(t["name"]) for t in book.get("translators") or [] if t.get("name")],
            "html_url": formats.get("text/html"),
            "text_url": text_url,
        }
        summaries = book.get("summaries") or []
        languages = book.get("languages") or []
        return SourceCandidate(
            id=f"gutenberg:{book['id']}",
            adapter=self.name,
            provider="gutenberg",
            kind="book",
            title=book["title"],
            authors=[display_name(a["name"]) for a in book.get("authors") or [] if a.get("name")],
            url=BOOK_URL.format(id=book["id"]),
            access="freeFullText",
            license=PUBLIC_DOMAIN if book.get("copyright") is False else None,
            description=summaries[0][:600] if summaries else "",
            language=languages[0] if languages else None,
            extra={k: v for k, v in extra.items() if v not in (None, [])},
        )
