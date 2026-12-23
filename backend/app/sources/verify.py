"""Verification: every candidate is checked before it enters a course, and failures are dropped and replaced.

Web pages: not denylisted (also after each redirect, at most 5), HTTP 200, a title that reasonably matches
the candidate's (token overlap, site suffixes like " | OpenStax" tolerated), and no clear paywall unless the
source is marked Buy. PDFs and plain text pass on HTTP 200 without a title check, since their bodies aren't
read. YouTube: `videos.list` when an API key is set (public, embeddable, 2 minutes to 2 hours, captions,
title), else the oEmbed endpoint (embeddable and title). `verify` never raises.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from html.parser import HTMLParser
from typing import Literal
from urllib.parse import urljoin

import httpx

from app.sources.base import SourceCandidate, VerificationResult
from app.sources.cache import REQUEST_TIMEOUT, USER_AGENT, fetch
from app.sources.denylist import is_denied
from app.sources.youtube import OEMBED_URL, VIDEO_PARTS, VIDEOS_URL, WATCH_URL, video_info, youtube_video_id

log = logging.getLogger("polymath.sources")

Failure = Literal[
    "denied",
    "unreachable",
    "not_found",
    "paywalled",
    "title_mismatch",
    "not_embeddable",
    "too_short",
    "too_long",
    "no_captions",
]

MAX_REDIRECTS = 5
MAX_PAGE_BYTES = 512 * 1024  # enough for the <head> and first heading of any sane page
# Videos shorter than this are teasers and Shorts; longer ones are livestream recordings and compilations.
# A full university lecture (50-90 minutes) fits, and lessons can play a range of a long video.
MIN_VIDEO_SECONDS = 2 * 60
MAX_VIDEO_SECONDS = 2 * 3600

_HTML_TYPES = ("text/html", "application/xhtml+xml")
_DOCUMENT_TYPES = ("application/pdf", "text/plain", "application/epub+zip")
_STOPWORDS = frozenset(
    {"a", "an", "and", "the", "of", "in", "on", "for", "to", "with", "by", "from", "at", "or"}
)
_SEPARATORS = re.compile(r"\s+[|\-–—·:»/]\s+|\s*\|\s*")  # noqa: RUF001 (en and em dashes separate titles)
# Clear paywall markers only: schema.org's paywall markup (which Google asks publishers to use), the
# article:content_tier meta tag, and phrases that appear only on locked pages.
_PAYWALL_JSONLD = re.compile(r'"isAccessibleForFree"\s*:\s*"?false"?', re.IGNORECASE)
_PAYWALL_PHRASES = (
    "subscribe to continue reading",
    "subscribe to read the full article",
    "this article is for subscribers only",
    "this content is for subscribers only",
    "to continue reading, subscribe",
    "purchase this article to continue",
    "buy article pdf",
)


def strip_html(text: str) -> str:
    """Plain text of an HTML fragment, whitespace collapsed."""
    parser = _TextParser()
    parser.feed(text)
    parser.close()
    return " ".join("".join(parser.parts).split())


def tokens(text: str) -> list[str]:
    """Lowercase words without accents, punctuation or stopwords (stopwords stay if they're all there is)."""
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in plain if not unicodedata.combining(c)).lower()
    words = re.sub(r"[^\w]+", " ", plain).split()
    meaningful = [w for w in words if w not in _STOPWORDS]
    return meaningful or words


def title_matches(expected: str, actual: str) -> bool:
    """Whether a page's title is reasonably the candidate's: most of the candidate's words appear in it, or
    the page title (or one of its " | "-separated parts) is mostly made of them. Conflicting numbers never
    match ("Calculus Volume 1" vs "Calculus Volume 2")."""
    wanted = set(tokens(expected))
    if not wanted:
        return True
    for segment in [actual, *_SEPARATORS.split(actual)]:
        found = set(tokens(segment))
        if not found:
            continue
        numbers_wanted = {w for w in wanted if w.isdigit()}
        numbers_found = {w for w in found if w.isdigit()}
        if numbers_wanted and numbers_found and not numbers_wanted & numbers_found:
            continue
        common = wanted & found
        if len(common) / len(wanted) >= 0.6:
            return True
        if len(common) >= min(2, len(wanted)) and len(common) / len(found) >= 0.8:
            return True
    return False


class _TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


class _PageParser(HTMLParser):
    """Collects <title>, og:title, the first <h1>, the content tier and visible text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: str | None = None
        self.og_title: str | None = None
        self.h1: str | None = None
        self.content_tier: str | None = None
        self.text: list[str] = []
        self._title: list[str] | None = None
        self._h1: list[str] | None = None
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k.lower(): (v or "").strip() for k, v in attrs}
        if tag == "title" and self.title is None:
            self._title = []
        elif tag == "meta":
            key = (values.get("property") or values.get("name") or "").lower()
            if key in ("og:title", "twitter:title") and not self.og_title:
                self.og_title = values.get("content") or None
            elif key == "article:content_tier":
                self.content_tier = (values.get("content") or "").lower()
        elif tag == "h1" and self.h1 is None:
            self._h1 = []
        elif tag in ("script", "style", "template", "svg"):
            self._hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "title" and self._title is not None:
            self.title = " ".join("".join(self._title).split()) or None
            self._title = None
        elif tag == "h1" and self._h1 is not None:
            self.h1 = " ".join("".join(self._h1).split()) or None
            self._h1 = None
        elif tag in ("script", "style", "template", "svg"):
            self._hidden = max(0, self._hidden - 1)

    def handle_data(self, data: str) -> None:
        if self._title is not None:
            self._title.append(data)
        if self._hidden:
            return
        if self._h1 is not None:
            self._h1.append(data)
        self.text.append(data)

    def titles(self) -> list[str]:
        return [t for t in (self.og_title, self.title, self.h1) if t]


def _fail(
    status: Failure, reason: str, *, url: str | None = None, title: str | None = None
) -> VerificationResult:
    return VerificationResult(ok=False, status=status, reason=reason, final_url=url, title=title)


def _minutes(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


async def verify(
    candidate: SourceCandidate, http: httpx.AsyncClient, *, youtube_api_key: str | None = None
) -> VerificationResult:
    """Check a candidate before it enters a course. Never raises; failures come back with a plain reason."""
    try:
        if (reason := is_denied(candidate.url)) is not None:
            return _fail("denied", reason, url=candidate.url)
        video_id = youtube_video_id(candidate.url)
        if video_id is not None:
            return await _verify_video(candidate, video_id, http, youtube_api_key)
        if candidate.provider == "youtube":
            return _fail("not_found", "The link is not a YouTube video.", url=candidate.url)
        return await _verify_page(candidate, http)
    except Exception:
        log.warning("verification failed", extra={"candidate": candidate.id}, exc_info=True)
        return _fail("unreachable", "The link could not be checked.", url=candidate.url)


async def _verify_page(candidate: SourceCandidate, http: httpx.AsyncClient) -> VerificationResult:
    url = candidate.url
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
    for _ in range(MAX_REDIRECTS + 1):
        try:
            async with http.stream(
                "GET", url, headers=headers, timeout=REQUEST_TIMEOUT, follow_redirects=False
            ) as response:
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not location:
                        return _fail("unreachable", "The link redirects nowhere.", url=url)
                    url = urljoin(url, location)
                    if (reason := is_denied(url)) is not None:
                        return _fail("denied", reason, url=url)
                    continue
                return await _check_page(candidate, response, url)
        except httpx.TimeoutException:
            return _fail("unreachable", "The page took too long to respond.", url=url)
        except httpx.HTTPError as exc:
            return _fail("unreachable", f"The page could not be reached ({type(exc).__name__}).", url=url)
    return _fail("unreachable", f"The link redirects more than {MAX_REDIRECTS} times.", url=url)


async def _check_page(candidate: SourceCandidate, response: httpx.Response, url: str) -> VerificationResult:
    status = response.status_code
    if status in (404, 410):
        return _fail("not_found", f"The page no longer exists (HTTP {status}).", url=url)
    if status == 402:
        return _fail("paywalled", "The page asks for payment (HTTP 402).", url=url)
    if status != 200:
        return _fail("unreachable", f"The page returned HTTP {status}, not 200.", url=url)
    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type in _DOCUMENT_TYPES:
        return VerificationResult(ok=True, final_url=url)
    if content_type and content_type not in _HTML_TYPES:
        return _fail("unreachable", f"The link is not a web page ({content_type}).", url=url)

    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) >= MAX_PAGE_BYTES:
            break
    raw = bytes(body[:MAX_PAGE_BYTES])
    try:
        html_text = raw.decode(response.charset_encoding or "utf-8", errors="replace")
    except LookupError:  # an unknown charset name
        html_text = raw.decode("utf-8", errors="replace")
    page = _PageParser()
    page.feed(html_text)
    titles = page.titles()
    shown = titles[0] if titles else None
    if not any(title_matches(candidate.title, t) for t in titles):
        found = f"“{shown}”" if shown else "no title"
        return _fail(
            "title_mismatch", f"The page has {found}, not “{candidate.title}”.", url=url, title=shown
        )
    if candidate.access != "buy" and _paywalled(html_text, page):
        return _fail(
            "paywalled",
            "The page is behind a paywall, but the source isn't marked Buy.",
            url=url,
            title=shown,
        )
    return VerificationResult(ok=True, final_url=url, title=shown)


def _paywalled(html_text: str, page: _PageParser) -> bool:
    if page.content_tier == "locked" or _PAYWALL_JSONLD.search(html_text):
        return True
    text = " ".join(" ".join(page.text).split()).lower()
    return any(phrase in text for phrase in _PAYWALL_PHRASES)


async def _verify_video(
    candidate: SourceCandidate, video_id: str, http: httpx.AsyncClient, api_key: str | None
) -> VerificationResult:
    url = WATCH_URL.format(id=video_id)
    if api_key:
        return await _verify_video_api(candidate, video_id, url, http, api_key)
    try:
        response = await http.get(
            OEMBED_URL,
            params={"url": url, "format": "json"},
            headers={"User-Agent": USER_AGENT},
            timeout=REQUEST_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        return _fail("unreachable", f"YouTube could not be reached ({type(exc).__name__}).", url=url)
    if response.status_code in (401, 403):
        return _fail("not_embeddable", "The video's owner doesn't allow embedding.", url=url)
    if response.status_code in (400, 404):
        return _fail("not_found", "The video is private, deleted or doesn't exist.", url=url)
    if response.status_code != 200:
        return _fail("unreachable", f"YouTube returned HTTP {response.status_code}.", url=url)
    try:
        title = str(response.json().get("title") or "")
    except ValueError:
        return _fail("unreachable", "YouTube's oEmbed response was not JSON.", url=url)
    return _video_title_check(candidate, title, url)


async def _verify_video_api(
    candidate: SourceCandidate, video_id: str, url: str, http: httpx.AsyncClient, api_key: str
) -> VerificationResult:
    data = await fetch(
        http, VIDEOS_URL, adapter="youtube", params={"part": VIDEO_PARTS, "id": video_id, "key": api_key}
    )
    if data is None:
        return _fail("unreachable", "The YouTube Data API could not be reached.", url=url)
    items = data.get("items") or []
    if not items:
        return _fail("not_found", "The video is private, deleted or doesn't exist.", url=url)
    info = video_info(items[0])
    title = info["title"] or None
    if info["privacy_status"] == "private":
        return _fail("not_found", "The video is private.", url=url, title=title)
    if info["upload_status"] not in (None, "processed") or info["live"] in ("live", "upcoming"):
        return _fail("unreachable", "The video isn't available to watch yet.", url=url, title=title)
    if info["embeddable"] is False:
        return _fail("not_embeddable", "The video's owner doesn't allow embedding.", url=url, title=title)
    duration = info["duration_seconds"]
    if duration is not None and duration < MIN_VIDEO_SECONDS:
        reason = (
            f"The video is {_minutes(duration)} long, shorter than the {_minutes(MIN_VIDEO_SECONDS)} minimum."
        )
        return _fail("too_short", reason, url=url, title=title)
    if duration is not None and duration > MAX_VIDEO_SECONDS:
        hours = MAX_VIDEO_SECONDS // 3600
        reason = f"The video is {_minutes(duration)} long, longer than the {hours}-hour maximum."
        return _fail("too_long", reason, url=url, title=title)
    if not info["has_captions"]:
        return _fail("no_captions", "The video has no captions.", url=url, title=title)
    return _video_title_check(candidate, info["title"], url)


def _video_title_check(candidate: SourceCandidate, title: str, url: str) -> VerificationResult:
    if not title_matches(candidate.title, title):
        return _fail(
            "title_mismatch", f"The video is “{title}”, not “{candidate.title}”.", url=url, title=title
        )
    return VerificationResult(ok=True, final_url=url, title=title)
