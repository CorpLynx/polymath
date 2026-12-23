"""arXiv export API (Atom): papers for advanced topics. Full text is open to read, but the API doesn't
report each paper's license, so candidates carry none and nothing is stored beyond the abstract.
"""

from __future__ import annotations

import re
from typing import Any
from xml.etree import ElementTree

import httpx

from app.sources.base import SEARCH_TTL, Cache, SourceCandidate, SourceQuery
from app.sources.cache import fetch_cached, guarded
from app.sources.verify import tokens

API_URL = "https://export.arxiv.org/api/query"
ABS_URL = "https://arxiv.org/abs/{id}"
NS = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}

_ABS_ID = re.compile(r"arxiv\.org/abs/(?P<id>.+?)(?P<version>v\d+)?$")


def search_query(query: SourceQuery) -> str:
    """Topic words ANDed, then any of the first three terms:
    `all:quantum AND all:cryptography AND (all:"bb84")`."""
    words = tokens(query.topic)[:6]
    expression = " AND ".join(f"all:{w}" for w in words)
    terms = [" ".join(re.sub(r'["()]', " ", t).split()) for t in query.terms[:3]]
    phrases = " OR ".join(f'all:"{t}"' for t in terms if t)
    if phrases:
        expression = f"{expression} AND ({phrases})" if expression else phrases
    return expression


def _text(element: ElementTree.Element, path: str) -> str:
    found = element.find(path, NS)
    return " ".join((found.text or "").split()) if found is not None else ""


def parse_feed(xml: str) -> list[dict[str, Any]]:
    # Python 3.12's expat resists entity-expansion attacks, and ElementTree never fetches external entities.
    root = ElementTree.fromstring(xml)  # noqa: S314
    if root.tag != f"{{{NS['atom']}}}feed":
        raise ValueError("not an Atom feed")
    papers = []
    for entry in root.findall("atom:entry", NS):
        match = _ABS_ID.search(_text(entry, "atom:id"))
        if match is None:  # error entries have ids like http://arxiv.org/api/errors#...
            continue
        primary = entry.find("arxiv:primary_category", NS)
        pdf = next(
            (link.get("href") for link in entry.findall("atom:link", NS) if link.get("title") == "pdf"), None
        )
        papers.append(
            {
                "id": match["id"],
                "version": match["version"],
                "title": _text(entry, "atom:title"),
                "summary": _text(entry, "atom:summary"),
                "authors": [_text(a, "atom:name") for a in entry.findall("atom:author", NS)],
                "published": _text(entry, "atom:published"),
                "categories": [c.get("term") for c in entry.findall("atom:category", NS) if c.get("term")],
                "primary_category": primary.get("term") if primary is not None else None,
                "doi": _text(entry, "arxiv:doi") or None,
                "journal_ref": _text(entry, "arxiv:journal_ref") or None,
                "pdf_url": pdf,
            }
        )
    return papers


class ArxivAdapter:
    name: str = "arxiv"

    async def search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        return await guarded(self.name, self._search(query, http, cache))

    async def _search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        expression = search_query(query)
        if not expression:
            return []
        papers = await fetch_cached(
            http,
            cache,
            API_URL,
            adapter=self.name,
            ttl_seconds=SEARCH_TTL,
            params={
                "search_query": expression,
                "start": 0,
                "max_results": max(1, query.max_results),
                "sortBy": "relevance",
                "sortOrder": "descending",
            },
            parse="text",
            reduce=parse_feed,
        )
        return [self._candidate(paper) for paper in (papers or [])[: query.max_results] if paper["title"]]

    def _candidate(self, paper: dict[str, Any]) -> SourceCandidate:
        published = paper["published"]
        extra_keys = ("version", "categories", "primary_category", "doi", "journal_ref", "pdf_url")
        return SourceCandidate(
            id=f"arxiv:{paper['id']}",
            adapter=self.name,
            provider="arxiv",
            kind="paper",
            title=paper["title"],
            authors=paper["authors"],
            url=ABS_URL.format(id=paper["id"]),
            access="freeFullText",
            description=paper["summary"][:1500],
            year=int(published[:4]) if published[:4].isdigit() else None,
            extra={k: paper[k] for k in extra_keys if paper[k]},
        )
