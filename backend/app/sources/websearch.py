"""Web search for providers without a built-in search tool: Brave Search or Tavily, chosen by
`SEARCH_API_PROVIDER`. Results are articles and guides; denylisted sites and YouTube links (the YouTube
adapter handles videos) are dropped, and store pages are marked Buy. Tavily is never asked for page content.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any

import httpx

from app.config import Settings
from app.schemas.course_package import SourceAccess
from app.sources.base import SEARCH_TTL, Cache, SourceAdapter, SourceCandidate, SourceQuery
from app.sources.cache import fetch_cached, guarded
from app.sources.denylist import host_in, is_denied, normalized_host
from app.sources.verify import strip_html
from app.sources.youtube import youtube_video_id

log = logging.getLogger("polymath.sources")

BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
TAVILY_URL = "https://api.tavily.com/search"

# Pages on these sites sell the work rather than show it.
STORE_DOMAINS = frozenset(
    {
        "amazon.com",
        "amazon.ca",
        "amazon.co.uk",
        "amazon.de",
        "amazon.fr",
        "amazon.es",
        "amazon.it",
        "amazon.nl",
        "amazon.co.jp",
        "amazon.in",
        "amazon.com.au",
        "amazon.com.br",
        "amazon.com.mx",
        "audible.com",
        "barnesandnoble.com",
        "bookshop.org",
        "booksamillion.com",
        "abebooks.com",
        "thriftbooks.com",
        "betterworldbooks.com",
        "powells.com",
        "waterstones.com",
        "blackwells.co.uk",
        "kobo.com",
        "ebay.com",
        "walmart.com",
        "target.com",
        "books.apple.com",
        "play.google.com",
        "chegg.com",
    }
)


def access_for(url: str) -> SourceAccess:
    host = normalized_host(url)
    return "buy" if host and host_in(host, STORE_DOMAINS) else "freeFullText"


def _candidate(
    adapter: str, api: str, url: str, title: str, description: str, extra: dict[str, Any]
) -> SourceCandidate:
    return SourceCandidate(
        id=f"{adapter}:{hashlib.sha256(url.encode()).hexdigest()[:16]}",
        adapter=adapter,
        provider="web",
        kind="article",
        title=title,
        url=url,
        access=access_for(url),
        description=description[:600],
        extra={"search_api": api, **{k: v for k, v in extra.items() if v not in (None, "")}},
    )


def _usable(url: str | None, title: str | None) -> bool:
    return bool(url and title) and is_denied(url or "") is None and youtube_video_id(url or "") is None


class BraveSearchAdapter:
    name: str = "web"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    async def search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        return await guarded(self.name, self._search(query, http, cache))

    async def _search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        results = await fetch_cached(
            http,
            cache,
            BRAVE_URL,
            adapter=self.name,
            ttl_seconds=SEARCH_TTL,
            params={
                "q": " ".join([query.topic, *query.terms[:3]]),
                "count": max(1, min(query.max_results, 20)),
                "search_lang": query.language,
                "safesearch": "strict",
            },
            headers={"Accept": "application/json", "X-Subscription-Token": self._api_key},
            reduce=lambda d: (d.get("web") or {}).get("results") or [],
        )
        candidates = []
        for r in results or []:
            if not _usable(r.get("url"), r.get("title")):
                continue
            extra = {"site": (r.get("profile") or {}).get("name"), "age": r.get("page_age")}
            candidate = _candidate(
                self.name,
                "brave",
                r["url"],
                strip_html(r["title"]),
                strip_html(r.get("description") or ""),
                extra,
            )
            candidate.language = r.get("language")
            candidates.append(candidate)
        return candidates[: query.max_results]


class TavilySearchAdapter:
    name: str = "web"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    async def search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        return await guarded(self.name, self._search(query, http, cache))

    async def _search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        results = await fetch_cached(
            http,
            cache,
            TAVILY_URL,
            adapter=self.name,
            ttl_seconds=SEARCH_TTL,
            headers={"Authorization": f"Bearer {self._api_key}"},
            json_body={
                "query": " ".join([query.topic, *query.terms[:3]]),
                "max_results": max(1, min(query.max_results, 20)),
                "search_depth": "basic",
                "topic": "general",
                "include_answer": False,
                "include_raw_content": False,  # never fetch the pages' text
                "include_images": False,
            },
            reduce=lambda d: d["results"],
        )
        candidates = [
            _candidate(
                self.name, "tavily", r["url"], r["title"], r.get("content") or "", {"score": r.get("score")}
            )
            for r in results or []
            if _usable(r.get("url"), r.get("title"))
        ]
        return candidates[: query.max_results]


def web_search_adapter(settings: Settings) -> SourceAdapter | None:
    """The configured web search adapter; None when `SEARCH_API_PROVIDER` or `SEARCH_API_KEY` is unset."""
    provider = (settings.search_api_provider or "").strip().lower()
    if not provider or settings.search_api_key is None:
        return None
    key = settings.search_api_key.get_secret_value()
    if provider == "brave":
        return BraveSearchAdapter(key)
    if provider == "tavily":
        return TavilySearchAdapter(key)
    log.warning("unknown search API provider; web search is off", extra={"provider": provider})
    return None
