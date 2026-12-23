"""URL verification: denylist, redirects, HTTP status, title match, paywall markers and YouTube checks."""

from __future__ import annotations

import copy
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from app.sources import verify as verify_module
from app.sources.base import SourceCandidate
from app.sources.verify import MAX_VIDEO_SECONDS, MIN_VIDEO_SECONDS, title_matches, verify
from app.sources.youtube import OEMBED_URL, VIDEOS_URL

# Mocks cover more endpoints than each test reaches; unmatched requests still fail (assert_all_mocked).
pytestmark = [pytest.mark.anyio, pytest.mark.respx(assert_all_called=False)]

FIXTURES = Path(__file__).parent / "fixtures" / "sources"
BOOK_URL = "https://openstax.org/details/books/chemistry-2e"
VIDEO_URL = "https://www.youtube.com/watch?v=FSyAehMdpyI"


def load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


def page(title: str, body: str = "<p>Free to read.</p>", head: str = "") -> str:
    return f"<!doctype html><html><head><title>{title}</title>{head}</head><body><h1>{title}</h1>{body}</body></html>"


def book(**overrides: Any) -> SourceCandidate:
    values: dict[str, Any] = {
        "id": "openstax:chemistry-2e",
        "adapter": "openstax",
        "provider": "openstax",
        "kind": "textbook",
        "title": "Chemistry 2e",
        "url": BOOK_URL,
        "access": "freeFullText",
        **overrides,
    }
    return SourceCandidate(**values)


def video(**overrides: Any) -> SourceCandidate:
    values: dict[str, Any] = {
        "id": "youtube:FSyAehMdpyI",
        "adapter": "youtube",
        "provider": "youtube",
        "kind": "video",
        "title": "The Nucleus: Crash Course Chemistry #1",
        "url": VIDEO_URL,
        "access": "freeFullText",
        **overrides,
    }
    return SourceCandidate(**values)


def video_listing(**changes: Any) -> dict[str, Any]:
    """videos.list for FSyAehMdpyI with `contentDetails`/`status`/`snippet` fields changed."""
    listing = load("youtube_videos.json")
    item = copy.deepcopy(next(i for i in listing["items"] if i["id"] == "FSyAehMdpyI"))
    for path, value in changes.items():
        part, field = path.split("__")
        item[part][field] = value
    return {**listing, "items": [item], "pageInfo": {"totalResults": 1, "resultsPerPage": 1}}


@pytest.fixture
async def http() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as client:
        yield client


# Web pages


async def test_a_matching_page_is_ok(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(BOOK_URL).respond(
        200, html=page("Chemistry 2e | OpenStax"), headers={"content-type": "text/html; charset=utf-8"}
    )
    result = await verify(book(), http)
    assert result.ok and result.status == "ok"
    assert result.final_url == BOOK_URL
    assert result.title == "Chemistry 2e | OpenStax"
    assert route.calls.last.request.extensions["timeout"]["read"] == 10.0


async def test_missing_page_is_not_found(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    respx_mock.get(BOOK_URL).respond(404, html=page("Page not found"))
    result = await verify(book(), http)
    assert (result.ok, result.status) == (False, "not_found")
    assert result.reason and "404" in result.reason


@pytest.mark.parametrize("status", [403, 500, 503])
async def test_other_statuses_are_unreachable(
    status: int, http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(BOOK_URL).respond(status)
    result = await verify(book(), http)
    assert (result.ok, result.status) == (False, "unreachable")


async def test_timeout_is_unreachable(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    respx_mock.get(BOOK_URL).mock(side_effect=httpx.ReadTimeout("slow"))
    result = await verify(book(), http)
    assert (result.ok, result.status) == (False, "unreachable")


async def test_redirects_are_followed_to_the_final_url(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get("http://openstax.org/details/books/chemistry-2e").respond(
        301, headers={"location": BOOK_URL}
    )
    respx_mock.get(BOOK_URL).respond(302, headers={"location": "/details/books/chemistry-2e/"})
    respx_mock.get(BOOK_URL + "/").respond(200, html=page("Chemistry 2e - OpenStax"))
    result = await verify(book(url="http://openstax.org/details/books/chemistry-2e"), http)
    assert result.ok
    assert result.final_url == BOOK_URL + "/"


async def test_redirect_to_a_denied_site_is_denied(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    start = "https://free-books.example.com/chemistry"
    respx_mock.get(start).respond(302, headers={"location": "https://libgen.rs/book/index.php?md5=1"})
    denied = respx_mock.get(url__startswith="https://libgen.rs/").respond(200, html=page("Chemistry 2e"))
    result = await verify(book(url=start, provider="web", adapter="web"), http)
    assert (result.ok, result.status) == (False, "denied")
    assert result.final_url == "https://libgen.rs/book/index.php?md5=1"
    assert result.reason and "Library Genesis" in result.reason
    assert denied.call_count == 0  # the denied site is never contacted


async def test_too_many_redirects(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    for i in range(7):
        respx_mock.get(f"https://example.org/{i}").respond(
            302, headers={"location": f"https://example.org/{i + 1}"}
        )
    result = await verify(book(url="https://example.org/0", provider="web"), http)
    assert (result.ok, result.status) == (False, "unreachable")
    assert result.reason and "5 times" in result.reason


async def test_a_denied_url_is_never_fetched(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    route = respx_mock.route().respond(200)
    result = await verify(book(url="https://annas-archive.org/md5/1", provider="web"), http)
    assert (result.ok, result.status) == (False, "denied")
    assert route.call_count == 0
    scheme = await verify(book(url="ftp://example.org/book.pdf", provider="web"), http)
    assert scheme.status == "denied"


async def test_title_mismatch(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    respx_mock.get(BOOK_URL).respond(200, html=page("Domain for sale | Parked"))
    result = await verify(book(), http)
    assert (result.ok, result.status) == (False, "title_mismatch")
    assert result.title == "Domain for sale | Parked"
    assert result.reason and "Chemistry 2e" in result.reason


async def test_og_title_or_heading_can_match(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    html = (
        '<html><head><title>OpenStax</title><meta property="og:title" content="Chemistry 2e"></head>'
        "<body><h1>Welcome</h1></body></html>"
    )
    respx_mock.get(BOOK_URL).respond(200, html=html)
    result = await verify(book(), http)
    assert result.ok and result.title == "Chemistry 2e"


async def test_paywall_markers_flag_free_sources(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    head = '<script type="application/ld+json">{"@type": "Article", "isAccessibleForFree": false}</script>'
    respx_mock.get("https://journal.example.org/a/1").respond(
        200, html=page("Reaction Kinetics Explained", head=head)
    )
    candidate = book(
        url="https://journal.example.org/a/1", title="Reaction Kinetics Explained", provider="web"
    )
    result = await verify(candidate, http)
    assert (result.ok, result.status) == (False, "paywalled")
    # A source marked Buy is expected to be paid.
    assert (await verify(candidate.model_copy(update={"access": "buy"}), http)).ok


async def test_paywall_phrases_and_content_tier(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get("https://news.example.org/1").respond(
        200, html=page("Why Ice Floats", body="<p>Subscribe to continue reading.</p>")
    )
    respx_mock.get("https://news.example.org/2").respond(
        200, html=page("Why Ice Floats", head='<meta property="article:content_tier" content="locked">')
    )
    for url in ("https://news.example.org/1", "https://news.example.org/2"):
        result = await verify(book(url=url, title="Why Ice Floats", provider="web"), http)
        assert result.status == "paywalled", url


async def test_paywall_words_in_scripts_are_ignored(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    body = '<script>var msg = "Subscribe to continue reading";</script><p>Free.</p>'
    respx_mock.get(BOOK_URL).respond(200, html=page("Chemistry 2e", body=body))
    assert (await verify(book(), http)).ok


async def test_pdfs_pass_without_reading_the_body(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    url = "https://arxiv.org/pdf/1802.05517v1"
    respx_mock.get(url).respond(200, content=b"%PDF-1.7", headers={"content-type": "application/pdf"})
    result = await verify(book(url=url, title="Quantum cryptography", provider="arxiv"), http)
    assert result.ok and result.title is None


async def test_non_pages_are_rejected(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    respx_mock.get(BOOK_URL).respond(200, content=b"\x89PNG", headers={"content-type": "image/png"})
    assert (await verify(book(), http)).status == "unreachable"


async def test_verification_never_raises(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(candidate: SourceCandidate, http: httpx.AsyncClient) -> None:
        raise RuntimeError("bug")

    monkeypatch.setattr(verify_module, "_verify_page", broken)
    result = await verify(book(), http)
    assert (result.ok, result.status) == (False, "unreachable")


@pytest.mark.parametrize(
    ("expected", "actual", "matches"),
    [
        ("Chemistry 2e", "Chemistry 2e | OpenStax", True),
        ("Chemistry 2e", "OpenStax :: Chemistry 2e", True),
        ("Stoichiometry", "Stoichiometry - Wikipedia", True),
        (
            "Chemistry - The Central Science",
            "Map: Chemistry - The Central Science (Brown et al.) - Chemistry LibreTexts",
            True,
        ),
        ("Map: Chemistry - The Central Science (Brown et al.)", "Chemistry - The Central Science", True),
        ("Éléments de chimie", "ELEMENTS DE CHIMIE", True),
        ("The Nucleus: Crash Course Chemistry #1", "The Nucleus: Crash Course Chemistry #1 - YouTube", True),
        ("Calculus Volume 1", "Calculus Volume 2 | OpenStax", False),
        ("The Nucleus: Crash Course Chemistry #1", "The Periodic Table: Crash Course Chemistry #4", False),
        ("General Chemistry", "Page not found", False),
        ("Organic Chemistry", "Chemistry", False),
        ("Chemistry 2e", "", False),
    ],
)
def test_title_matching(expected: str, actual: str, matches: bool) -> None:
    assert title_matches(expected, actual) is matches


# YouTube without an API key: oEmbed


async def test_youtube_oembed_ok(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(OEMBED_URL).respond(200, json=load("youtube_oembed_ok.json"))
    result = await verify(video(), http)
    assert result.ok and result.title == "The Nucleus: Crash Course Chemistry #1"
    assert result.final_url == VIDEO_URL
    assert route.calls.last.request.url.params["url"] == VIDEO_URL


async def test_youtube_oembed_not_embeddable(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    respx_mock.get(OEMBED_URL).respond(401, text="Unauthorized")
    result = await verify(video(), http)
    assert (result.ok, result.status) == (False, "not_embeddable")


@pytest.mark.parametrize("status", [400, 404])
async def test_youtube_oembed_missing_video(
    status: int, http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(OEMBED_URL).respond(status, text="Not Found")
    assert (await verify(video(), http)).status == "not_found"


async def test_youtube_oembed_title_mismatch(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    respx_mock.get(OEMBED_URL).respond(200, json=load("youtube_oembed_ok.json"))
    result = await verify(video(title="The Periodic Table: Crash Course Chemistry #4"), http)
    assert result.status == "title_mismatch"


async def test_youtube_links_found_by_web_search_are_checked_as_videos(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(OEMBED_URL).respond(200, json=load("youtube_oembed_ok.json"))
    candidate = video(provider="web", adapter="web", url="https://youtu.be/FSyAehMdpyI")
    result = await verify(candidate, http)
    assert result.ok and result.final_url == VIDEO_URL


# YouTube with an API key: videos.list


async def test_youtube_api_ok(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(VIDEOS_URL).respond(200, json=video_listing())
    oembed = respx_mock.get(OEMBED_URL).respond(500)
    result = await verify(video(), http, youtube_api_key="yt-key")
    assert result.ok and result.title == "The Nucleus: Crash Course Chemistry #1"
    params = route.calls.last.request.url.params
    assert (params["id"], params["key"], params["part"]) == (
        "FSyAehMdpyI",
        "yt-key",
        "snippet,contentDetails,status",
    )
    assert oembed.call_count == 0


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"status__embeddable": False}, "not_embeddable"),
        ({"contentDetails__duration": "PT45S"}, "too_short"),
        ({"contentDetails__duration": "PT3H5M"}, "too_long"),
        ({"contentDetails__caption": "false"}, "no_captions"),
        ({"status__privacyStatus": "private"}, "not_found"),
        ({"snippet__title": "Unrelated Vlog"}, "title_mismatch"),
    ],
)
async def test_youtube_api_rejections(
    changes: dict[str, Any], status: str, http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(VIDEOS_URL).respond(200, json=video_listing(**changes))
    result = await verify(video(), http, youtube_api_key="yt-key")
    assert (result.ok, result.status) == (False, status)
    assert result.reason


async def test_youtube_api_deleted_video(http: httpx.AsyncClient, respx_mock: respx.MockRouter) -> None:
    respx_mock.get(VIDEOS_URL).respond(
        200, json={"kind": "youtube#videoListResponse", "items": [], "pageInfo": {}}
    )
    assert (await verify(video(), http, youtube_api_key="yt-key")).status == "not_found"


async def test_youtube_api_failure_is_unreachable(
    http: httpx.AsyncClient, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(VIDEOS_URL).respond(403, json={"error": {"code": 403, "message": "quotaExceeded"}})
    assert (await verify(video(), http, youtube_api_key="yt-key")).status == "unreachable"


def test_video_bounds() -> None:
    assert MIN_VIDEO_SECONDS == 120 and MAX_VIDEO_SECONDS == 7200
