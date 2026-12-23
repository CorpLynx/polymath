"""YouTube Data API v3: `search.list` finds videos (100 quota units, cached a day), and `videos.list` adds
duration, captions, embeddability and license (1 unit, cached 30 days). Videos are embedded, never downloaded.
"""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

from app.sources.base import METADATA_TTL, SEARCH_TTL, Cache, SourceCandidate, SourceQuery
from app.sources.cache import fetch_cached, guarded
from app.sources.denylist import normalized_host, registrable_domain

SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
OEMBED_URL = "https://www.youtube.com/oembed"
WATCH_URL = "https://www.youtube.com/watch?v={id}"
VIDEO_PARTS = "snippet,contentDetails,status"

STANDARD_LICENSE = "Standard YouTube License"
CREATIVE_COMMONS_LICENSE = "CC BY 3.0"  # the only Creative Commons license YouTube offers

_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_DURATION = re.compile(r"^P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$")


def parse_duration(value: str | None) -> int | None:
    """ISO 8601 duration as YouTube writes it ("PT15M51S", "P1DT2H") -> seconds."""
    match = _DURATION.match(value or "")
    if not match or not any(match.groups()):
        return None
    weeks, days, hours, minutes, seconds = (float(g) if g else 0.0 for g in match.groups())
    return int(((weeks * 7 + days) * 24 + hours) * 3600 + minutes * 60 + seconds)


def youtube_video_id(url: str) -> str | None:
    """The video ID in a youtube.com/watch, youtu.be, /embed/, /shorts/ or /live/ link."""
    host = normalized_host(url)
    if host is None:
        return None
    domain = registrable_domain(host)
    parts = urlsplit(url.strip())
    segments = [s for s in parts.path.split("/") if s]
    candidate: str | None = None
    if domain == "youtu.be" and segments:
        candidate = segments[0]
    elif domain in ("youtube.com", "youtube-nocookie.com"):
        if parts.path.rstrip("/") == "/watch":
            values = parse_qs(parts.query).get("v")
            candidate = values[0] if values else None
        elif len(segments) >= 2 and segments[0] in ("embed", "shorts", "live", "v"):
            candidate = segments[1]
    return candidate if candidate and _VIDEO_ID.match(candidate) else None


def video_info(item: dict[str, Any]) -> dict[str, Any]:
    """The fields Polymath uses from a `videos.list` item, flattened (and small enough to cache)."""
    snippet = item.get("snippet") or {}
    details = item.get("contentDetails") or {}
    status = item.get("status") or {}
    return {
        "id": item["id"],
        "title": snippet.get("title") or "",
        "description": (snippet.get("description") or "")[:1000],
        "channel": snippet.get("channelTitle"),
        "channel_id": snippet.get("channelId"),
        "published_at": snippet.get("publishedAt"),
        "live": snippet.get("liveBroadcastContent") or "none",
        "language": snippet.get("defaultAudioLanguage") or snippet.get("defaultLanguage"),
        "duration_seconds": parse_duration(details.get("duration")),
        "has_captions": str(details.get("caption", "")).lower() == "true",
        "licensed_content": details.get("licensedContent"),
        "embeddable": status.get("embeddable"),
        "privacy_status": status.get("privacyStatus"),
        "upload_status": status.get("uploadStatus"),
        "license": status.get("license"),
    }


def _reduce_search(data: dict[str, Any]) -> list[dict[str, Any]]:
    results = []
    for item in data.get("items") or []:
        ident = item.get("id") or {}
        snippet = item.get("snippet") or {}
        if ident.get("kind") != "youtube#video" or not ident.get("videoId"):
            continue
        results.append(
            {
                "id": ident["videoId"],
                # search.list escapes HTML entities in titles and descriptions; videos.list doesn't.
                "title": html.unescape(snippet.get("title") or ""),
                "description": html.unescape(snippet.get("description") or ""),
                "channel": snippet.get("channelTitle"),
                "published_at": snippet.get("publishedAt"),
                "live": snippet.get("liveBroadcastContent") or "none",
            }
        )
    return results


def _reduce_videos(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [video_info(item) for item in data.get("items") or []]


def _year(timestamp: str | None) -> int | None:
    return int(timestamp[:4]) if timestamp and timestamp[:4].isdigit() else None


class YouTubeAdapter:
    name: str = "youtube"

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    async def search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        return await guarded(self.name, self._search(query, http, cache))

    async def _search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        params = {
            "part": "snippet",
            "type": "video",
            "q": " ".join([query.topic, *query.terms[:3]]),
            "maxResults": max(1, min(query.max_results, 50)),
            "relevanceLanguage": query.language,
            "safeSearch": "strict",
            "videoEmbeddable": "true",
        }
        key = {"key": self._api_key}
        found = await fetch_cached(
            http,
            cache,
            SEARCH_URL,
            adapter=self.name,
            ttl_seconds=SEARCH_TTL,
            params=params,
            secret_params=key,
            reduce=_reduce_search,
        )
        if not found:
            return []
        details = await fetch_cached(
            http,
            cache,
            VIDEOS_URL,
            adapter=self.name,
            ttl_seconds=METADATA_TTL,
            params={"part": VIDEO_PARTS, "id": ",".join(v["id"] for v in found)},
            secret_params=key,
            reduce=_reduce_videos,
        )
        by_id = {v["id"]: v for v in details or []}
        candidates = []
        for hit in found:
            info = by_id.get(hit["id"])
            if info is not None and (
                info["privacy_status"] != "public" or info["live"] in ("live", "upcoming")
            ):
                continue
            if info is None and hit["live"] in ("live", "upcoming"):
                continue
            merged = {**hit, **info} if info else hit
            candidates.append(self._candidate(merged, detailed=info is not None))
        return candidates

    def _candidate(self, video: dict[str, Any], *, detailed: bool) -> SourceCandidate:
        channel = video.get("channel")
        return SourceCandidate(
            id=f"youtube:{video['id']}",
            adapter=self.name,
            provider="youtube",
            kind="video",
            title=video["title"],
            authors=[channel] if channel else [],
            url=WATCH_URL.format(id=video["id"]),
            access="freeFullText",
            license=CREATIVE_COMMONS_LICENSE
            if video.get("license") == "creativeCommon"
            else STANDARD_LICENSE,
            description=video.get("description") or "",
            language=video.get("language"),
            year=_year(video.get("published_at")),
            duration_seconds=video.get("duration_seconds"),
            embeddable=video.get("embeddable") if detailed else None,
            has_captions=video.get("has_captions") if detailed else None,
            channel=channel,
            extra={
                k: video[k]
                for k in ("channel_id", "published_at", "licensed_content", "privacy_status")
                if video.get(k) is not None
            },
        )
