"""Excerpts: the text of the source sections a lesson cites, so the writer and the fact check work from what
the source says instead of from memory.

Only openly licensed providers are read: OpenStax, LibreTexts, and Wikipedia and Wikibooks (both have the
provider `wikipedia`). The source policy allows storing and excerpting their text. Other sources (Open Library
scans, arXiv PDFs, web articles, videos) give no excerpt and stay cited by title and locator, as before.

- OpenStax and LibreTexts: the page in the source's `section_urls` for the locator (exact, or the longest
  section key the locator starts with, so "ch. 2 Reading Poetry" finds "ch. 2"), fetched like a link check:
  manual redirects, each checked against the denylist, at most 2 MB, HTML only. The main content is kept and
  scripts, navigation, headers, footers and asides are dropped.
- Wikipedia and Wikibooks: the MediaWiki API's rendered text of the section the locator names, or the lead
  when the locator names none.

Formulas written in MathML become TeX (their TeX annotation, or converted). Excerpts are cached for
30 days, cut to 10,000 characters, and dropped when shorter than 200 (placeholder pages). Nothing here
raises: a source that can't be read gives None, and the lesson is written without it.
"""

from __future__ import annotations

import html
import logging
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

import httpx

from app.schemas.base import APIModel
from app.schemas.course_package import Source
from app.sources.base import Cache
from app.sources.cache import REQUEST_TIMEOUT, USER_AGENT, cache_key, cached
from app.sources.denylist import is_denied

log = logging.getLogger("polymath.sources")

READABLE_PROVIDERS = frozenset({"openstax", "libretexts", "wikipedia"})
MAX_EXCERPT_CHARS = 10_000
MIN_EXCERPT_CHARS = 200  # shorter pages are placeholders ("Copy here once tech is in place.")
EXCERPT_TTL = 30 * 24 * 3600
MAX_FETCH_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 5
WHOLE_SOURCE = re.compile(r"^\s*(full text|whole (book|text)|general)\b", re.IGNORECASE)

_DROP = re.compile(
    r"(?is)<(script|style|noscript|nav|header|footer|aside|form|svg|button|template)\b.*?</\1\s*>"
    r"|<sup\b[^>]*class=\"[^\"]*reference[^\"]*\"[^>]*>.*?</sup>"
    r"|<span\b[^>]*class=\"[^\"]*mw-editsection[^\"]*\"[^>]*>.*?</span>"
    r"|<!--.*?-->"
)
_BLOCK_END = re.compile(
    r"(?i)</(p|div|li|tr|h[1-6]|blockquote|pre|section|table|dd|dt|figcaption)\s*>|<br\s*/?>"
)
_TAG = re.compile(r"(?s)<[^>]+>")
_MATH = re.compile(r"(?is)<math\b([^>]*)>(.*?)</math\s*>")
_TEX = re.compile(r'(?is)<annotation\b[^>]*encoding="application/x-tex"[^>]*>(.*?)</annotation\s*>')
_ALTTEXT = re.compile(r'(?i)\balttext="([^"]*)"')
# The element holding a page's content, most specific first: LibreTexts' content section, OpenStax's page, a
# main element that isn't a dialog, an article, the body.
_MAIN = (
    re.compile(r'(?i)<(section)\b[^>]*class="[^"]*\bmt-content-container\b[^"]*"[^>]*>'),
    re.compile(r'(?i)<(div)\b[^>]*data-type="page"[^>]*>'),
    re.compile(r"(?i)<(main)\b(?![^>]*\bmodal)[^>]*>"),
    re.compile(r"(?i)<(article)\b[^>]*>"),
    re.compile(r"(?i)<(body)\b[^>]*>"),
)


def _element(page: str, start: re.Match[str]) -> str:
    """The inner HTML of the element `start` opens, up to its matching end tag (nested ones counted)."""
    tag = start.group(1).lower()
    depth = 1
    for m in re.finditer(rf"(?i)<(/?){tag}\b[^>]*>", page[start.end() :]):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return page[start.end() : start.end() + m.start()]
    return page[start.end() :]


class Excerpt(APIModel):
    source_id: str
    locator: str
    license: str | None = None
    url: str
    text: str


def readable(source: Source) -> bool:
    return source.access == "freeFullText" and source.provider in READABLE_PROVIDERS


@dataclass
class _Node:
    tag: str
    attrs: dict[str, str]
    children: list[_Node | str] = field(default_factory=list)


class _MathParser(HTMLParser):
    """A MathML fragment as a tree (HTML-tolerant, so named entities and loose markup are fine)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("root", {})
        self.stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag.lower(), {k: v or "" for k, v in attrs})
        self.stack[-1].children.append(node)
        if tag.lower() not in ("mspace", "none", "mprescripts"):
            self.stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag.lower():
                del self.stack[i:]
                return

    def handle_data(self, data: str) -> None:
        self.stack[-1].children.append(data)


_SKIP = frozenset({"annotation", "annotation-xml", "mphantom"})


def _tex(node: _Node | str) -> str:
    """Presentation MathML as TeX: powers, indices, fractions and roots keep their structure."""
    if isinstance(node, str):
        return node.strip()
    if node.tag in _SKIP:
        return ""
    if node.tag == "mspace":
        return " "
    parts = [_tex(c) for c in node.children if not isinstance(c, _Node) or c.tag not in _SKIP]
    parts = [p for p in parts if p]
    group = [f"{{{p}}}" for p in parts]
    if node.tag in ("msup", "mover") and len(parts) == 2:
        return f"{parts[0]}^{group[1]}"
    if node.tag in ("msub", "munder") and len(parts) == 2:
        return f"{parts[0]}_{group[1]}"
    if node.tag in ("msubsup", "munderover") and len(parts) == 3:
        return f"{parts[0]}_{group[1]}^{group[2]}"
    if node.tag == "mfrac" and len(parts) == 2:
        return f"\\frac{group[0]}{group[1]}"
    if node.tag == "msqrt":
        return f"\\sqrt{{{' '.join(parts)}}}"
    if node.tag == "mroot" and len(parts) == 2:
        return f"\\sqrt[{parts[1]}]{group[0]}"
    if node.tag == "mtr":
        return " & ".join(parts)
    if node.tag == "mtable":
        return " \\\\ ".join(parts)
    return " ".join(parts)


def _math(match: re.Match[str]) -> str:
    """A MathML formula as `$TeX$`: its TeX annotation when it has one, else converted from the MathML."""
    if tex := _TEX.search(match.group(2)):
        return f" ${html.unescape(tex.group(1)).strip()}$ "
    parser = _MathParser()
    parser.feed(match.group(0))
    parser.close()
    converted = " ".join(_tex(parser.root).split())
    if not converted and (alt := _ALTTEXT.search(match.group(1))):
        converted = html.unescape(alt.group(1))
    return f" ${converted}$ " if converted else " "


def html_to_text(page: str) -> str:
    """The readable text of a page's main content, one paragraph per line, with formulas as TeX."""
    for pattern in _MAIN:
        if match := pattern.search(page):
            page = _element(page, match)
            break
    page = _DROP.sub(" ", page)
    page = _MATH.sub(_math, page)
    page = _BLOCK_END.sub("\n", page)
    text = html.unescape(_TAG.sub(" ", page))
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def section_url(source: Source, locator: str) -> str | None:
    """The page for `locator`: an exact section, or the longest section key the locator starts with."""
    urls = source.section_urls
    if locator in urls:
        return urls[locator]
    keys = [k for k in urls if locator.startswith(f"{k} ") or locator.startswith(f"{k}:")]
    return urls[max(keys, key=len)] if keys else None


async def _get_page(url: str, http: httpx.AsyncClient) -> str | None:
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}
    for _ in range(MAX_REDIRECTS + 1):
        if is_denied(url) is not None:
            return None
        async with http.stream(
            "GET", url, headers=headers, timeout=REQUEST_TIMEOUT, follow_redirects=False
        ) as r:
            if r.is_redirect and (location := r.headers.get("location")):
                url = urljoin(url, location)
                continue
            content_type = r.headers.get("content-type", "").split(";")[0].strip().lower()
            if r.status_code != 200 or content_type not in ("text/html", "application/xhtml+xml"):
                return None
            body = bytearray()
            async for chunk in r.aiter_bytes():
                body += chunk
                if len(body) > MAX_FETCH_BYTES:
                    return None
            return bytes(body).decode(r.charset_encoding or "utf-8", errors="replace")
    return None


async def _page_text(url: str, http: httpx.AsyncClient) -> str | None:
    page = await _get_page(url, http)
    text = html_to_text(page) if page else ""
    return text or None


async def _wiki_text(url: str, locator: str, http: httpx.AsyncClient) -> str | None:
    parts = urlsplit(url)
    if not parts.path.startswith("/wiki/"):
        return None
    api = f"{parts.scheme}://{parts.netloc}/w/api.php"
    title = unquote(parts.path.removeprefix("/wiki/"))
    headers = {"User-Agent": USER_AGENT}
    section = "0"
    params: dict[str, str | int]
    if locator.strip() and not WHOLE_SOURCE.match(locator):
        params = {
            "action": "parse",
            "page": title,
            "prop": "sections",
            "format": "json",
            "redirects": 1,
        }
        listed = await http.get(api, params=params, headers=headers, timeout=REQUEST_TIMEOUT)
        sections = listed.json().get("parse", {}).get("sections", []) if listed.status_code == 200 else []
        wanted = locator.strip().lower()
        found = [s for s in sections if html_to_text(s.get("line", "")).lower().startswith(wanted)]
        found = found or [s for s in sections if wanted.startswith(html_to_text(s.get("line", "")).lower())]
        if not found:
            return None
        section = str(found[0]["index"])
    params = {
        "action": "parse",
        "page": title,
        "section": section,
        "prop": "text",
        "format": "json",
        "disabletoc": 1,
        "disableeditsection": 1,
        "redirects": 1,
    }
    r = await http.get(api, params=params, headers=headers, timeout=REQUEST_TIMEOUT)
    if r.status_code != 200:
        return None
    rendered = r.json().get("parse", {}).get("text", {}).get("*", "")
    return html_to_text(f"<body>{rendered}</body>") or None


async def excerpt(source: Source, locator: str, http: httpx.AsyncClient, cache: Cache) -> Excerpt | None:
    """The cited part of an openly licensed source, or None."""
    if not readable(source) or not source.url:
        return None
    if source.provider == "wikipedia":
        url, key = source.url, cache_key("excerpt", source.url, {"section": locator})

        async def produce() -> str | None:
            return await _wiki_text(source.url or "", locator, http)
    else:
        found = section_url(source, locator)
        if found is None:
            return None
        url, key = found, cache_key("excerpt", found)

        async def produce() -> str | None:
            return await _page_text(url, http)

    try:
        text = await cached(cache, key, EXCERPT_TTL, produce)
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("excerpt failed", extra={"source": source.id, "error": type(exc).__name__})
        return None
    if not text or len(text) < MIN_EXCERPT_CHARS:
        return None
    return Excerpt(
        source_id=source.id, locator=locator, license=source.license, url=url, text=text[:MAX_EXCERPT_CHARS]
    )
