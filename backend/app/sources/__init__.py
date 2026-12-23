"""Source adapters, denylist, verification and caching (see `app.sources.base`)."""

from __future__ import annotations

from app.config import Settings
from app.sources.arxiv import ArxivAdapter
from app.sources.base import SourceAdapter
from app.sources.gutenberg import GutendexAdapter
from app.sources.libretexts import LibreTextsAdapter
from app.sources.openlibrary import OpenLibraryAdapter
from app.sources.openstax import OpenStaxAdapter
from app.sources.websearch import web_search_adapter
from app.sources.wikipedia import wikibooks_adapter, wikipedia_adapter
from app.sources.youtube import YouTubeAdapter


def adapters_for(settings: Settings) -> list[SourceAdapter]:
    """Every adapter that can run with these settings. The keyless ones always do; YouTube needs
    `YOUTUBE_API_KEY`, and web search needs `SEARCH_API_PROVIDER` plus `SEARCH_API_KEY`."""
    adapters: list[SourceAdapter] = [
        OpenStaxAdapter(),
        LibreTextsAdapter(),
        OpenLibraryAdapter(),
        GutendexAdapter(),
        ArxivAdapter(),
        wikipedia_adapter(),
        wikibooks_adapter(),
    ]
    if settings.youtube_api_key is not None:
        adapters.append(YouTubeAdapter(settings.youtube_api_key.get_secret_value()))
    if (web := web_search_adapter(settings)) is not None:
        adapters.append(web)
    return adapters
