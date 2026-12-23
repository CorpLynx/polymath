"""Source adapters against recorded responses (tests/fixtures/sources). No network: respx answers every request.

YouTube, Brave and Tavily fixtures follow the providers' documented response shapes (no keys to record with);
all others are trimmed recordings of the real public APIs.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from app.sources import adapters_for, arxiv, gutenberg, libretexts, openlibrary, openstax, websearch
from app.sources import youtube as yt
from app.sources.arxiv import ArxivAdapter, search_query
from app.sources.base import SourceAdapter, SourceQuery
from app.sources.cache import MemoryCache
from app.sources.gutenberg import GutendexAdapter, display_name
from app.sources.libretexts import LibreTextsAdapter
from app.sources.openlibrary import OpenLibraryAdapter, access_for
from app.sources.openstax import OpenStaxAdapter, cc_license
from app.sources.websearch import BraveSearchAdapter, TavilySearchAdapter
from app.sources.wikipedia import wikibooks_adapter, wikipedia_adapter
from app.sources.youtube import YouTubeAdapter, parse_duration, youtube_video_id
from tests.conftest import make_settings

# Mocks cover more endpoints than each test reaches; unmatched requests still fail (assert_all_mocked).
pytestmark = [pytest.mark.anyio, pytest.mark.respx(assert_all_called=False)]

FIXTURES = Path(__file__).parent / "fixtures" / "sources"
OPENSTAX_ARCHIVE = "https://openstax.org/apps/archive/20260604.144757/contents/"
CHEM2E_TOC = OPENSTAX_ARCHIVE + "7fccc9cf-9b71-44f6-800b-f9457fd64335@3be4b60.json"
ARXIV_FEED = json.loads((FIXTURES / "arxiv_search.json").read_text())


def load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
async def http() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as client:
        yield client


def mock_openstax(router: respx.MockRouter, *, missing_toc: bool = True) -> dict[str, respx.Route]:
    """Chemistry 2e has a recorded table of contents; other books' archive files 404 (or reuse it)."""
    toc = load("openstax_toc_chemistry-2e.json")
    other = httpx.Response(404) if missing_toc else httpx.Response(200, json=toc)
    return {
        "catalog": router.get(openstax.CMS_URL).respond(json=load("openstax_catalog.json")),
        "release": router.get(openstax.RELEASE_URL).respond(json=load("openstax_release.json")),
        "toc": router.get(CHEM2E_TOC).respond(json=toc),
        "other_tocs": router.get(url__startswith=OPENSTAX_ARCHIVE).mock(return_value=other),
    }


def mock_libretexts(router: respx.MockRouter, *, failing_toc: bool = True) -> dict[str, respx.Route]:
    """Two recorded tables of contents; the third book's fails with 500 (or reuses the second)."""
    toc = libretexts.TOC_URL
    third = (
        httpx.Response(500)
        if failing_toc
        else httpx.Response(200, json=load("libretexts_toc_chem-78699.json"))
    )
    return {
        "search": router.get(libretexts.SEARCH_URL).respond(json=load("libretexts_search.json")),
        "toc1": router.get(toc.format(book_id="chem-342361")).respond(
            json=load("libretexts_toc_chem-342361.json")
        ),
        "toc2": router.get(toc.format(book_id="chem-78699")).respond(
            json=load("libretexts_toc_chem-78699.json")
        ),
        "toc3": router.get(toc.format(book_id="chem-21655")).mock(return_value=third),
    }


def mock_youtube(router: respx.MockRouter) -> dict[str, respx.Route]:
    return {
        "search": router.get(yt.SEARCH_URL).respond(json=load("youtube_search.json")),
        "videos": router.get(yt.VIDEOS_URL).respond(json=load("youtube_videos.json")),
    }


# OpenStax


async def test_openstax_ranks_live_books_and_reads_the_table_of_contents(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    routes = mock_openstax(respx_mock)
    found = await OpenStaxAdapter().search(SourceQuery(topic="Chemistry"), http, MemoryCache())

    # The retired "Chemistry" and the unrelated "Biology 2e" are left out.
    assert [c.id for c in found] == ["openstax:chemistry-2e", "openstax:chemistry-atoms-first-2e"]
    chem = found[0]
    assert (chem.provider, chem.kind, chem.access, chem.adapter) == (
        "openstax",
        "textbook",
        "freeFullText",
        "openstax",
    )
    assert chem.title == "Chemistry 2e"
    assert chem.url == "https://openstax.org/books/chemistry-2e/pages/1-introduction"
    assert chem.extra["details_url"] == "https://openstax.org/details/books/chemistry-2e"
    assert chem.license == "CC BY-NC-SA 4.0"
    assert chem.authors == ["Paul Flowers"]  # senior authors only
    assert (chem.year, chem.language) == (2019, "en")
    assert chem.description.startswith("Chemistry 2e is designed")
    assert [(s.locator, s.title) for s in chem.sections[:3]] == [
        ("ch. 1", "Essential Ideas"),
        ("§1.1", "Chemistry in Context"),
        ("§1.2", "Phases and Classification of Matter"),
    ]
    assert chem.sections[0].url == "https://openstax.org/books/chemistry-2e/pages/1-introduction"
    assert chem.sections[1].url == "https://openstax.org/books/chemistry-2e/pages/1-1-chemistry-in-context"
    assert [s.locator for s in chem.sections if s.locator.startswith("ch.")] == ["ch. 1", "ch. 2"]
    # The other book's archive file is missing (404): it's still a candidate, without sections.
    assert found[1].sections == []
    assert routes["other_tocs"].call_count == 1


async def test_openstax_filters_by_language_and_relevance(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    mock_openstax(respx_mock)
    cache = MemoryCache()
    assert await OpenStaxAdapter().search(SourceQuery(topic="Chemistry", language="es"), http, cache) == []
    assert await OpenStaxAdapter().search(SourceQuery(topic="Medieval poetry"), http, cache) == []
    biology = await OpenStaxAdapter().search(SourceQuery(topic="Biology"), http, cache)
    assert [c.id for c in biology] == ["openstax:biology-2e"]


def test_cc_license_names() -> None:
    assert cc_license("https://creativecommons.org/licenses/by/4.0/") == "CC BY 4.0"
    assert cc_license("http://creativecommons.org/licenses/by-nc-sa/4.0/") == "CC BY-NC-SA 4.0"
    assert cc_license("https://creativecommons.org/publicdomain/zero/1.0/") == "CC0 1.0"
    assert cc_license(None) is None


# LibreTexts


async def test_libretexts_parses_books_and_chapters(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    mock_libretexts(respx_mock)
    found = await LibreTextsAdapter().search(SourceQuery(topic="general chemistry"), http, MemoryCache())

    assert [c.id for c in found] == [
        "libretexts:chem-342361",
        "libretexts:chem-78699",
        "libretexts:chem-21655",
    ]
    video_book, atoms, central = found
    assert atoms.title == "Chemistry - Atoms First"
    assert (
        atoms.url
        == "https://chem.libretexts.org/Bookshelves/General_Chemistry/Chemistry_-_Atoms_First_1e_(OpenSTAX)"
    )
    assert (atoms.provider, atoms.kind, atoms.access) == ("libretexts", "textbook", "freeFullText")
    assert atoms.authors == ["OpenSTAX"]
    assert atoms.license == "CC BY"
    assert central.license == "CC BY-NC-SA 4.0"  # version from the licenseversion:40 tag
    assert video_book.license is None and video_book.authors == []
    assert [(s.locator, s.title) for s in atoms.sections[:3]] == [
        ("ch. 1", "Essential Ideas of Chemistry"),
        ("§1.1", "Chemistry in Context"),
        ("§1.2", "Phases and Classification of Matter"),
    ]
    assert (
        atoms.sections[1].url == atoms.url + "/01%3A_Essential_Ideas_of_Chemistry/1.1%3A_Chemistry_in_Context"
    )
    assert ("§10.1", "Electron Configuration of Atoms (Video)") in [
        (s.locator, s.title) for s in video_book.sections
    ]
    assert "TitlePage" not in [s.title for s in video_book.sections]  # front matter isn't numbered
    assert central.sections == []  # its table of contents failed (500)


# Open Library


async def test_openlibrary_maps_ebook_access(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(openlibrary.SEARCH_URL).respond(json=load("openlibrary_search.json"))
    found = await OpenLibraryAdapter().search(SourceQuery(topic="latin grammar"), http, MemoryCache())

    assert [(c.title, c.access) for c in found] == [
        ("Latin grammar", "freeFullText"),
        ("Workbook for Wheelock's Latin Grammar", "borrow"),
        ("Wheelock's Latin grammar", "borrow"),
        ("A latin grammar", "buy"),
    ]
    wheelock = found[2]
    assert wheelock.id.startswith("openlibrary:OL") and wheelock.id.endswith("W")
    assert wheelock.url == "https://openlibrary.org/works/" + wheelock.id.split(":")[1]
    assert (wheelock.provider, wheelock.kind, wheelock.license) == ("openlibrary", "book", None)
    assert wheelock.authors and wheelock.year is not None
    assert wheelock.extra["ebook_access"] == "borrowable"
    assert all(c.language in ("en", None) for c in found)
    assert route.calls.last.request.url.params["q"] == "latin grammar"


def test_openlibrary_access_rules() -> None:
    assert access_for("borrowable") == "borrow"
    assert access_for("lendable") == "borrow"
    assert access_for("public") == "freeFullText"
    assert access_for("printdisabled") == "buy"
    assert access_for("no_ebook") == "buy"
    assert access_for(None) == "buy"


# Gutendex


async def test_gutendex_parses_public_domain_books(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(gutenberg.SEARCH_URL).respond(json=load("gutendex_search.json"))
    found = await GutendexAdapter().search(SourceQuery(topic="caesar"), http, MemoryCache())

    assert [c.id for c in found] == ["gutenberg:6400", "gutenberg:10657", "gutenberg:1522", "gutenberg:218"]
    gallic = found[1]
    assert gallic.title == '"De Bello Gallico" and Other Commentaries'
    assert gallic.authors == ["Julius Caesar"]
    assert gallic.url == "https://www.gutenberg.org/ebooks/10657"
    assert (gallic.provider, gallic.kind, gallic.access) == ("gutenberg", "book", "freeFullText")
    assert gallic.license == "Public domain in the USA"
    assert gallic.extra["translators"] == ["W. A. McDevitte"]
    assert found[3].language == "la"
    assert found[2].authors == ["William Shakespeare"]


def test_gutenberg_display_names() -> None:
    assert display_name("Caesar, Julius") == "Julius Caesar"
    assert display_name("Suetonius") == "Suetonius"
    assert display_name("Thomson, Alexander, M.D.") == "Alexander Thomson, M.D."
    assert display_name("Holmes, T. Rice (Thomas Rice)") == "T. Rice Holmes"


# arXiv


async def test_arxiv_parses_the_atom_feed(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(arxiv.API_URL).respond(
        text=ARXIV_FEED["body"], headers={"content-type": ARXIV_FEED["content_type"]}
    )
    found = await ArxivAdapter().search(SourceQuery(topic="Quantum cryptography"), http, MemoryCache())

    assert [c.id for c in found] == ["arxiv:1109.3235", "arxiv:1802.05517", "arxiv:quant-ph/0106043"]
    paper = found[1]
    assert paper.title == "Quantum cryptography: key distribution and beyond"
    assert paper.authors == ["Akshata Shenoy H.", "Anirban Pathak", "R. Srikanth"]
    assert paper.url == "https://arxiv.org/abs/1802.05517"
    assert (paper.provider, paper.kind, paper.access, paper.license) == (
        "arxiv",
        "paper",
        "freeFullText",
        None,
    )
    assert paper.year == 2018
    assert paper.extra["doi"] == "10.12743/quanta.v6i1.57"
    assert paper.extra["primary_category"] == "quant-ph"
    assert paper.extra["pdf_url"] == "https://arxiv.org/pdf/1802.05517v1"
    assert paper.description.startswith("Uniquely among the sciences")
    assert route.calls.last.request.url.params["search_query"] == "all:quantum AND all:cryptography"


def test_arxiv_query_building() -> None:
    query = SourceQuery(topic="Quantum cryptography", terms=["BB84", 'key "distribution"'])
    assert (
        search_query(query) == 'all:quantum AND all:cryptography AND (all:"BB84" OR all:"key distribution")'
    )


async def test_arxiv_malformed_feed_returns_nothing(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(arxiv.API_URL).respond(text="<feed><entry>")
    assert await ArxivAdapter().search(SourceQuery(topic="quantum"), http, MemoryCache()) == []


# Wikipedia and Wikibooks


async def test_wikipedia_articles_in_search_order(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get("https://en.wikipedia.org/w/api.php").respond(json=load("wikipedia_search.json"))
    found = await wikipedia_adapter().search(SourceQuery(topic="stoichiometry"), http, MemoryCache())

    assert [c.title for c in found] == [
        "Stoichiometry",
        "Ecological stoichiometry",
        "Pfitzner\u2013Moffatt oxidation",
    ]
    article = found[0]
    assert article.id == "wikipedia:en:Stoichiometry"
    assert article.url == "https://en.wikipedia.org/wiki/Stoichiometry"
    assert (article.provider, article.kind, article.access) == ("wikipedia", "article", "freeFullText")
    assert article.license == "CC BY-SA 4.0"
    assert article.description.startswith("Stoichiometry ( ) is the relationships")
    assert route.calls.last.request.url.params["generator"] == "search"


async def test_wikibooks_groups_pages_into_books(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get("https://en.wikibooks.org/w/api.php").respond(json=load("wikibooks_search.json"))
    found = await wikibooks_adapter().search(SourceQuery(topic="general chemistry"), http, MemoryCache())

    assert len(found) == 1
    book = found[0]
    assert book.id == "wikibooks:en:General_Chemistry"
    assert (book.adapter, book.provider, book.kind) == ("wikibooks", "wikipedia", "textbook")
    assert book.title == "General Chemistry"
    assert book.url == "https://en.wikibooks.org/wiki/General_Chemistry"
    assert book.description.startswith("Welcome to the General Chemistry wikibook")
    assert [s.locator for s in book.sections] == ["Book Cover", "Units", "Introduction"]
    assert book.sections[1].url == "https://en.wikibooks.org/wiki/General_Chemistry/Units"


# YouTube


async def test_youtube_merges_search_and_details(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    routes = mock_youtube(respx_mock)
    found = await YouTubeAdapter("yt-key").search(SourceQuery(topic="chemistry"), http, MemoryCache())

    # The live stream is skipped.
    assert [c.id for c in found] == ["youtube:FSyAehMdpyI", "youtube:0RRVV4Diomg", "youtube:ccLicense01"]
    nucleus, _, cc = found
    assert nucleus.title == "The Nucleus: Crash Course Chemistry #1"
    assert nucleus.url == "https://www.youtube.com/watch?v=FSyAehMdpyI"
    assert (nucleus.provider, nucleus.kind, nucleus.access) == ("youtube", "video", "freeFullText")
    assert nucleus.license == "Standard YouTube License"
    assert (nucleus.duration_seconds, nucleus.embeddable, nucleus.has_captions) == (611, True, True)
    assert (nucleus.channel, nucleus.authors, nucleus.year) == ("CrashCourse", ["CrashCourse"], 2013)
    assert cc.license == "CC BY 3.0"
    assert cc.title == "Balancing Equations & Stoichiometry"
    assert cc.has_captions is False

    search_params = routes["search"].calls.last.request.url.params
    assert search_params["key"] == "yt-key" and search_params["videoEmbeddable"] == "true"
    assert search_params["type"] == "video"
    video_params = routes["videos"].calls.last.request.url.params
    assert video_params["id"] == "FSyAehMdpyI,0RRVV4Diomg,ccLicense01,liveStream1"
    assert video_params["part"] == "snippet,contentDetails,status"


async def test_youtube_without_details_still_returns_search_hits(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(yt.SEARCH_URL).respond(json=load("youtube_search.json"))
    respx_mock.get(yt.VIDEOS_URL).respond(403, json={"error": {"code": 403, "message": "quotaExceeded"}})
    found = await YouTubeAdapter("yt-key").search(SourceQuery(topic="chemistry"), http, MemoryCache())
    assert [c.id for c in found] == ["youtube:FSyAehMdpyI", "youtube:0RRVV4Diomg", "youtube:ccLicense01"]
    assert found[0].duration_seconds is None and found[0].embeddable is None
    assert found[2].title == "Balancing Equations & Stoichiometry"  # unescaped from search.list


async def test_youtube_api_key_stays_out_of_the_cache(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    mock_youtube(respx_mock)
    cache = MemoryCache()
    await YouTubeAdapter("secret-yt-key").search(SourceQuery(topic="chemistry"), http, cache)
    stored = json.dumps(cache._entries)
    assert "secret-yt-key" not in stored
    assert len(cache._entries) == 2


def test_youtube_helpers() -> None:
    assert parse_duration("PT15M51S") == 951
    assert parse_duration("PT1H2M3S") == 3723
    assert parse_duration("P1DT1S") == 86401
    assert parse_duration("P0D") == 0
    assert parse_duration("") is None and parse_duration("15:51") is None
    assert youtube_video_id("https://www.youtube.com/watch?v=FSyAehMdpyI&t=30") == "FSyAehMdpyI"
    assert youtube_video_id("https://youtu.be/FSyAehMdpyI") == "FSyAehMdpyI"
    assert youtube_video_id("https://www.youtube-nocookie.com/embed/FSyAehMdpyI?start=5") == "FSyAehMdpyI"
    assert youtube_video_id("https://m.youtube.com/shorts/FSyAehMdpyI") == "FSyAehMdpyI"
    assert youtube_video_id("https://www.youtube.com/@crashcourse") is None
    assert youtube_video_id("https://notyoutube.com/watch?v=FSyAehMdpyI") is None


# Web search


async def test_brave_results_skip_denied_and_youtube_and_mark_stores(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(websearch.BRAVE_URL).respond(json=load("brave_search.json"))
    found = await BraveSearchAdapter("brave-key").search(
        SourceQuery(topic="stoichiometry"), http, MemoryCache()
    )

    assert [(c.title, c.access) for c in found] == [
        ("Stoichiometry (article) | Khan Academy", "freeFullText"),
        ("Stoichiometry Workbook: Amazon.com: Books", "buy"),
        ("4.3: Reaction Stoichiometry - Chemistry LibreTexts", "freeFullText"),
    ]
    khan = found[0]
    assert khan.id.startswith("web:") and len(khan.id) == len("web:") + 16
    assert (khan.adapter, khan.provider, khan.kind, khan.language) == ("web", "web", "article", "en")
    assert khan.description.startswith("Stoichiometry is the relationship")
    assert (
        found[2].description
        == "A balanced chemical equation may be used to describe a reaction's stoichiometry."
    )
    assert khan.extra["search_api"] == "brave" and khan.extra["site"] == "Khan Academy"
    request = route.calls.last.request
    assert request.headers["X-Subscription-Token"] == "brave-key"
    assert request.url.params["q"] == "stoichiometry"


async def test_tavily_posts_the_query_without_asking_for_page_content(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.post(websearch.TAVILY_URL).respond(json=load("tavily_search.json"))
    query = SourceQuery(topic="stoichiometry", max_results=5)
    found = await TavilySearchAdapter("tvly-key").search(query, http, MemoryCache())

    assert [(c.url, c.access) for c in found] == [
        ("https://www.britannica.com/science/stoichiometry", "freeFullText"),
        ("https://bookshop.org/p/books/chemistry-workbook-for-dummies/123", "buy"),
    ]
    assert found[0].extra == {"search_api": "tavily", "score": 0.81025416}
    request = route.calls.last.request
    assert request.headers["Authorization"] == "Bearer tvly-key"
    body = json.loads(request.content)
    assert body["query"] == "stoichiometry" and body["max_results"] == 5
    assert body["include_raw_content"] is False


# Registry


def test_adapters_for_settings() -> None:
    names = [a.name for a in adapters_for(make_settings())]
    assert names == ["openstax", "libretexts", "openlibrary", "gutenberg", "arxiv", "wikipedia", "wikibooks"]

    full = adapters_for(make_settings(youtube_api_key="yt", search_api_provider="Brave", search_api_key="b"))
    assert [a.name for a in full][-2:] == ["youtube", "web"]
    assert isinstance(full[-1], BraveSearchAdapter)
    tavily = adapters_for(make_settings(search_api_provider="tavily", search_api_key="t"))
    assert isinstance(tavily[-1], TavilySearchAdapter)

    assert "web" not in [a.name for a in adapters_for(make_settings(search_api_provider="brave"))]
    assert "web" not in [a.name for a in adapters_for(make_settings(search_api_key="b"))]
    assert "web" not in [
        a.name for a in adapters_for(make_settings(search_api_provider="bing", search_api_key="b"))
    ]


# Behavior every adapter shares


def every_adapter() -> list[SourceAdapter]:
    return [
        OpenStaxAdapter(),
        LibreTextsAdapter(),
        OpenLibraryAdapter(),
        GutendexAdapter(),
        ArxivAdapter(),
        wikipedia_adapter(),
        wikibooks_adapter(),
        YouTubeAdapter("yt-key"),
        BraveSearchAdapter("brave-key"),
        TavilySearchAdapter("tvly-key"),
    ]


FAILURES: dict[str, httpx.Response | Exception] = {
    "timeout": httpx.ReadTimeout("timed out"),
    "connect_error": httpx.ConnectError("no route to host"),
    "server_error": httpx.Response(503, text="Service Unavailable"),
    "not_found": httpx.Response(404, json={"error": "not found"}),
    "malformed_json": httpx.Response(
        200, text="<html>not json</html>", headers={"content-type": "application/json"}
    ),
    "unexpected_shape": httpx.Response(200, json={"unexpected": ["shape"]}),
}


@pytest.mark.parametrize("failure", list(FAILURES))
@pytest.mark.parametrize("adapter", every_adapter(), ids=lambda a: type(a).__name__ + ":" + a.name)
async def test_failures_return_nothing_and_log_a_warning(
    adapter: SourceAdapter,
    failure: str,
    http: httpx.AsyncClient,
    respx_mock: respx.MockRouter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    effect = FAILURES[failure]
    route = respx_mock.route()
    if isinstance(effect, httpx.Response):
        route.mock(return_value=effect)
    else:
        route.mock(side_effect=effect)
    with caplog.at_level(logging.WARNING, logger="polymath.sources"):
        found = await adapter.search(SourceQuery(topic="chemistry"), http, MemoryCache())
    assert found == []
    if failure != "unexpected_shape":  # some APIs legitimately answer {} for "no results"
        assert any(r.levelno == logging.WARNING for r in caplog.records)
    assert all("yt-key" not in r.getMessage() and "yt-key" not in str(r.__dict__) for r in caplog.records)


@pytest.mark.parametrize("adapter", every_adapter(), ids=lambda a: type(a).__name__ + ":" + a.name)
async def test_requests_use_a_ten_second_timeout(
    adapter: SourceAdapter, http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.route().respond(503)
    await adapter.search(SourceQuery(topic="chemistry"), http, MemoryCache())
    assert route.call_count >= 1
    assert route.calls.last.request.extensions["timeout"] == {
        "connect": 10.0,
        "read": 10.0,
        "write": 10.0,
        "pool": 10.0,
    }


def mock_everything(router: respx.MockRouter) -> None:
    """Every endpoint succeeds (failed responses are never cached, so they would be retried)."""
    mock_openstax(router, missing_toc=False)
    mock_libretexts(router, failing_toc=False)
    mock_youtube(router)
    router.get(openlibrary.SEARCH_URL).respond(json=load("openlibrary_search.json"))
    router.get(gutenberg.SEARCH_URL).respond(json=load("gutendex_search.json"))
    router.get(arxiv.API_URL).respond(text=ARXIV_FEED["body"])
    router.get("https://en.wikipedia.org/w/api.php").respond(json=load("wikipedia_search.json"))
    router.get("https://en.wikibooks.org/w/api.php").respond(json=load("wikibooks_search.json"))
    router.get(websearch.BRAVE_URL).respond(json=load("brave_search.json"))
    router.post(websearch.TAVILY_URL).respond(json=load("tavily_search.json"))


@pytest.mark.parametrize("adapter", every_adapter(), ids=lambda a: type(a).__name__ + ":" + a.name)
async def test_second_search_is_served_from_the_cache(
    adapter: SourceAdapter, http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    mock_everything(respx_mock)
    cache = MemoryCache()
    query = SourceQuery(topic="chemistry")
    first = await adapter.search(query, http, cache)
    calls = len(respx_mock.calls)
    assert first and calls >= 1
    second = await adapter.search(query, http, cache)
    assert len(respx_mock.calls) == calls  # no new HTTP request
    assert second == first


async def test_failed_responses_are_not_cached(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(openlibrary.SEARCH_URL)
    route.side_effect = [httpx.Response(502), httpx.Response(200, json=load("openlibrary_search.json"))]
    cache = MemoryCache()
    query = SourceQuery(topic="latin grammar")
    assert await OpenLibraryAdapter().search(query, http, cache) == []
    assert len(await OpenLibraryAdapter().search(query, http, cache)) == 4
    assert route.call_count == 2
