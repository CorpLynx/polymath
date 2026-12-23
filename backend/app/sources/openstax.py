"""OpenStax: free, openly licensed textbooks. The CMS API's title-only search misses most topics, so the
adapter caches the whole catalog (about 130 books, 30 days) and ranks it locally. The top books get their
table of contents from the REX archive (`release.json` names each book's current version), so a citation
can open its section.
"""

from __future__ import annotations

import asyncio
import re
from functools import partial
from html.parser import HTMLParser
from typing import Any

import httpx

from app.sources.base import METADATA_TTL, SEARCH_TTL, Cache, SectionLink, SourceCandidate, SourceQuery
from app.sources.cache import fetch_cached, guarded
from app.sources.verify import strip_html, tokens

CMS_URL = "https://openstax.org/apps/cms/api/v2/pages/"
RELEASE_URL = "https://openstax.org/rex/release.json"
ARCHIVE_URL = "https://openstax.org{archive}/contents/{uuid}@{version}.json"
BOOK_URL = "https://openstax.org/details/books/{slug}"
PAGE_URL = "https://openstax.org/books/{slug}/pages/{page}"
FIELDS = "title,book_state,cnx_id,description,authors,license_url,publish_date,book_subjects,webview_rex_link"
TOC_BOOKS = 3  # tables of contents fetched per search (each archive file is about 200 KB)

_CC_URL = re.compile(
    r"creativecommons\.org/(?:licenses/([a-z-]+)|publicdomain/(zero))/(\d\.\d)", re.IGNORECASE
)


def cc_license(url: str | None) -> str | None:
    """`https://creativecommons.org/licenses/by-nc-sa/4.0/` -> `CC BY-NC-SA 4.0`."""
    match = _CC_URL.search(url or "")
    if not match:
        return None
    code, zero, version = match.groups()
    return f"CC0 {version}" if zero else f"CC {code.upper()} {version}"


def _reduce_catalog(data: dict[str, Any]) -> list[dict[str, Any]]:
    books = []
    for item in data["items"]:
        people = [a.get("value") or {} for a in item.get("authors") or [] if a.get("type") == "author"]
        senior = [p["name"] for p in people if p.get("senior_author") and p.get("name")]
        books.append(
            {
                "slug": item["meta"]["slug"],
                "locale": item["meta"].get("locale"),
                "title": item["title"],
                "state": item.get("book_state"),
                "uuid": item.get("cnx_id"),
                "description": strip_html(item.get("description") or "")[:600],
                "authors": (senior or [p["name"] for p in people if p.get("name")])[:6],
                "license_url": item.get("license_url"),
                "read_url": item.get("webview_rex_link") or None,
                "published": item.get("publish_date"),
                "subjects": [
                    s.get("subject_name") for s in item.get("book_subjects") or [] if s.get("subject_name")
                ],
            }
        )
    return books


def _reduce_release(data: dict[str, Any]) -> dict[str, Any]:
    versions = {
        uuid: book["defaultVersion"] for uuid, book in data["books"].items() if book.get("defaultVersion")
    }
    return {"archive": data["archiveUrl"], "versions": versions}


class _TocTitle(HTMLParser):
    """Splits an archive title: `<span class="os-number">1.1</span>…<span class="os-text">Matter</span>`."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.number = ""
        self.text = ""
        self.plain = ""
        self._classes: list[list[str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._classes.append((dict(attrs).get("class") or "").split())

    def handle_endtag(self, tag: str) -> None:
        if self._classes:
            self._classes.pop()

    def handle_data(self, data: str) -> None:
        self.plain += data
        active = {c for classes in self._classes for c in classes}
        if "os-part-text" in active:
            return
        if "os-number" in active:
            self.number += data
        elif "os-text" in active:
            self.text += data


def _split_title(raw: str) -> tuple[str, str]:
    parser = _TocTitle()
    parser.feed(raw)
    parser.close()
    text = parser.text or parser.plain
    return " ".join(parser.number.split()), " ".join(text.split())


def _first_page(node: dict[str, Any]) -> str | None:
    if "contents" not in node:
        return node.get("slug")
    for child in node["contents"]:
        if (slug := _first_page(child)) is not None:
            return slug
    return None


def _sections(book_slug: str, data: dict[str, Any]) -> list[dict[str, Any]]:
    """Chapters ("ch. 3") and numbered sections ("§3.1") from an archive book tree, in reading order."""
    found: list[dict[str, Any]] = []

    def walk(node: dict[str, Any]) -> None:
        for child in node.get("contents") or []:
            number, title = _split_title(child.get("title") or "")
            if "contents" in child:
                page = _first_page(child)
                if child.get("toc_type") == "chapter" and number and page:
                    found.append(
                        {
                            "locator": f"ch. {number}",
                            "title": title,
                            "url": PAGE_URL.format(slug=book_slug, page=page),
                        }
                    )
                walk(child)
            elif number and "." in number and child.get("slug"):
                url = PAGE_URL.format(slug=book_slug, page=child["slug"])
                found.append({"locator": f"§{number}", "title": title, "url": url})

    walk(data["tree"])
    return found


def _score(book: dict[str, Any], words: set[str]) -> int:
    title = set(tokens(book["title"]))
    subjects = set(tokens(" ".join(book["subjects"])))
    description = set(tokens(book["description"]))
    return 3 * len(words & title) + 2 * len(words & subjects) + len(words & description)


class OpenStaxAdapter:
    name: str = "openstax"

    async def search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        return await guarded(self.name, self._search(query, http, cache))

    async def _search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        catalog = await fetch_cached(
            http,
            cache,
            CMS_URL,
            adapter=self.name,
            ttl_seconds=METADATA_TTL,
            params={"type": "books.Book", "fields": FIELDS, "limit": 250},
            reduce=_reduce_catalog,
        )
        if not catalog:
            return []
        words = set(tokens(" ".join([query.topic, *query.terms])))
        scored = [
            (score, book)
            for book in catalog
            if book["state"] == "live" and (book["locale"] or "en") == query.language
            if (score := _score(book, words)) >= 2
        ]
        scored.sort(key=lambda pair: (-pair[0], pair[1]["title"]))
        books = [book for _, book in scored[: query.max_results]]
        release = await self._release(http, cache) if books else None
        tocs = await asyncio.gather(*(self._toc(http, cache, book, release) for book in books[:TOC_BOOKS]))
        return [self._candidate(book, tocs[i] if i < len(tocs) else []) for i, book in enumerate(books)]

    async def _release(self, http: httpx.AsyncClient, cache: Cache) -> dict[str, Any] | None:
        release: dict[str, Any] | None = await fetch_cached(
            http, cache, RELEASE_URL, adapter=self.name, ttl_seconds=SEARCH_TTL, reduce=_reduce_release
        )
        return release

    async def _toc(
        self, http: httpx.AsyncClient, cache: Cache, book: dict[str, Any], release: dict[str, Any] | None
    ) -> list[SectionLink]:
        version = (release or {}).get("versions", {}).get(book["uuid"])
        if release is None or version is None:
            return []
        url = ARCHIVE_URL.format(archive=release["archive"], uuid=book["uuid"], version=version)
        sections = await fetch_cached(
            http,
            cache,
            url,
            adapter=self.name,
            ttl_seconds=METADATA_TTL,
            reduce=partial(_sections, book["slug"]),
        )
        return [SectionLink.model_validate(s) for s in sections or []]

    def _candidate(self, book: dict[str, Any], sections: list[SectionLink]) -> SourceCandidate:
        published = book.get("published") or ""
        return SourceCandidate(
            id=f"openstax:{book['slug']}",
            adapter=self.name,
            provider="openstax",
            kind="textbook",
            title=book["title"],
            authors=book["authors"],
            # The book's first page in the reader. The details page is a script-rendered app whose title is
            # always "OpenStax", so it can't pass verification's title check.
            url=book.get("read_url") or BOOK_URL.format(slug=book["slug"]),
            access="freeFullText",
            license=cc_license(book.get("license_url")),
            description=book["description"],
            language=book.get("locale") or "en",
            year=int(published[:4]) if published[:4].isdigit() else None,
            sections=sections,
            extra={
                "subjects": book["subjects"],
                "openstax_uuid": book["uuid"],
                "details_url": BOOK_URL.format(slug=book["slug"]),
            },
        )
