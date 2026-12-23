"""Stage 4, verify and rank: apply the source policy and pick the course's sources.

Every candidate passes the denylist; real builds also fetch each link (`app.sources.verify`), and failures are
recorded as rejected sources. The model then ranks what's left. The server enforces the rules it can check
itself: candidates it never offered can't come back, "buy" books are dropped when the brief asks for free
sources only, and the course gets exactly one core text (a free one when there is one).
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from app.pipeline.context import BuildContext, StageError, StageResult
from app.pipeline.stages.brief import BriefOutput
from app.pipeline.stages.discover_sources import COURSE, Discovered
from app.schemas.base import APIModel
from app.schemas.course_package import RejectedSource, Source
from app.schemas.pipeline import ObjectiveGraph, RankedSource, RankedSources, SourceLocator
from app.sources.base import SourceCandidate
from app.sources.denylist import is_denied
from app.sources.verify import verify

MAX_RANKED = 60
PARALLEL_CHECKS = 8
MAX_SECTIONS_SHOWN = 40
BOOKISH = {"textbook", "book", "course"}


class VerifiedSource(APIModel):
    """A package source plus what the outline needs to place it: its role and which parts cover what."""

    source: Source
    role: str
    score: float
    locators: list[SourceLocator] = []


class Verified(APIModel):
    sources: list[VerifiedSource]  # core text first, then by score
    rejected: list[RejectedSource]


def shortlist(discovered: Discovered) -> list[SourceCandidate]:
    """At most MAX_RANKED candidates: the whole-course results first, then the clusters' in turn."""
    by_id = {c.id: c for c in discovered.candidates}
    lists = sorted(discovered.clusters, key=lambda h: h.cluster != COURSE)
    order: list[str] = []
    depth = max((len(h.candidate_ids) for h in lists), default=0)
    for i in range(depth):
        for hits in lists:
            if i < len(hits.candidate_ids) and hits.candidate_ids[i] not in order:
                order.append(hits.candidate_ids[i])
    order += [c.id for c in discovered.candidates if c.id not in order]
    return [by_id[i] for i in order[:MAX_RANKED]]


def slug(candidate_id: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", candidate_id.lower()).strip("-")[:60] or "source"
    name, n = base, 2
    while name in taken:
        name, n = f"{base}-{n}", n + 1
    taken.add(name)
    return name


def for_ranking(candidate: SourceCandidate) -> dict[str, Any]:
    """The metadata the ranker sees (descriptions trimmed; no keys or adapter internals)."""
    return {
        "candidateId": candidate.id,
        "title": candidate.title,
        "authors": candidate.authors[:5],
        "provider": candidate.provider,
        "kind": candidate.kind,
        "access": candidate.access,
        "license": candidate.license,
        "year": candidate.year,
        "description": candidate.description[:400],
        "durationSeconds": candidate.duration_seconds,
        "channel": candidate.channel,
        "parts": [s.locator + (f" {s.title}" if s.title else "") for s in candidate.sections][
            :MAX_SECTIONS_SHOWN
        ],
    }


def rank_problems(ids: set[str]) -> Any:
    def check(ranked: RankedSources) -> list[str]:
        problems = ranked.issues(ids)
        if not any(s.role != "reject" for s in ranked.sources):
            problems.append("keep at least one source (every candidate has the role reject)")
        return problems

    return check


def to_source(candidate: SourceCandidate, ranked: RankedSource, source_id: str) -> Source:
    sections = [s.locator for s in candidate.sections]
    sections += [loc.locator for loc in ranked.locators if loc.locator not in sections]
    return Source(
        id=source_id,
        kind=candidate.kind,
        title=candidate.title,
        authors=candidate.authors,
        url=candidate.url,
        provider=candidate.provider,
        access=candidate.access,
        license=candidate.license,
        sections=sections,
        section_urls={s.locator: s.url for s in candidate.sections if s.url},
        ai_summary="; ".join(ranked.reasons[:2]),
    )


def pick_core(kept: list[tuple[SourceCandidate, RankedSource]]) -> int:
    """Index of the core text: the ranker's choice unless it's a video, else the best free book-like source,
    else the best non-video, else the best."""
    for i, (candidate, ranked) in enumerate(kept):
        if ranked.role == "core" and candidate.kind != "video":
            return i
    for test in (
        lambda c: c.kind in BOOKISH and c.access == "freeFullText",
        lambda c: c.kind in BOOKISH,
        lambda c: c.kind != "video",
    ):
        for i, (candidate, _) in enumerate(kept):
            if test(candidate):
                return i
    return 0


async def run(ctx: BuildContext) -> StageResult:
    b = ctx.output("brief", BriefOutput)
    graph = ctx.output("curriculum_map", ObjectiveGraph)
    discovered = ctx.output("discover_sources", Discovered)
    rejected: list[RejectedSource] = []
    candidates: list[SourceCandidate] = []
    for candidate in shortlist(discovered):
        if (reason := is_denied(candidate.url)) is not None:
            rejected.append(RejectedSource(title=candidate.title, url=candidate.url, reason=reason))
        else:
            candidates.append(candidate)

    failed = 0
    if ctx.verify_links and candidates:
        await ctx.say(f"Checking {len(candidates)} links")
        gate = asyncio.Semaphore(PARALLEL_CHECKS)
        key = ctx.settings.youtube_api_key
        youtube_key = key.get_secret_value() if key is not None else None

        async def check(candidate: SourceCandidate) -> bool:
            async with gate:
                result = await verify(candidate, ctx.http, youtube_api_key=youtube_key)
            if not result.ok:
                rejected.append(
                    RejectedSource(title=candidate.title, url=candidate.url, reason=result.reason or "")
                )
            return result.ok

        passed = await asyncio.gather(*(check(c) for c in candidates))
        failed = passed.count(False)
        candidates = [c for c, ok in zip(candidates, passed, strict=True) if ok]
    if not candidates:
        raise StageError("None of the sources found passed their checks.")

    await ctx.say("Ranking sources")
    by_id = {c.id: c for c in candidates}
    ranked = await ctx.structured(
        "source_rank",
        {
            "level": b.brief.level,
            "goal": b.brief.goal,
            "formats": ", ".join(b.brief.formats),
            "book_budget": b.brief.book_budget,
            "objectives": [
                {"id": o.id, "text": o.text, "bloomLevel": o.bloom_level, "cluster": o.cluster}
                for o in graph.objectives
            ],
            "candidates": [for_ranking(c) for c in candidates],
        },
        RankedSources,
        check=rank_problems(set(by_id)),
    )
    kept: list[tuple[SourceCandidate, RankedSource]] = []
    for entry in sorted(ranked.sources, key=lambda s: -s.score):
        candidate = by_id[entry.candidate_id]
        if entry.role == "reject":
            reason = entry.reasons[0] if entry.reasons else "Not a good fit for this course."
            rejected.append(RejectedSource(title=candidate.title, url=candidate.url, reason=reason))
        elif b.brief.book_budget == "free_only" and candidate.access == "buy":
            rejected.append(
                RejectedSource(
                    title=candidate.title,
                    url=candidate.url,
                    reason="It has to be bought, and the brief asks for free sources only.",
                )
            )
        elif all(k[0].id != candidate.id for k in kept):
            kept.append((candidate, entry))
    if not kept:
        raise StageError("None of the sources found suit this course.")
    core = kept.pop(pick_core(kept))
    kept.insert(0, core)
    taken: set[str] = set()
    sources: list[VerifiedSource] = []
    for i, (candidate, entry) in enumerate(kept):
        source = to_source(candidate, entry, slug(candidate.id, taken))
        source.is_core = i == 0
        role = "core" if i == 0 else ("supporting" if entry.role == "core" else entry.role)
        sources.append(VerifiedSource(source=source, role=role, score=entry.score, locators=entry.locators))
    warnings = [f"{failed} sources failed their link checks and were left out."] if failed else []
    output = Verified(sources=sources, rejected=rejected)
    return StageResult(
        output.model_dump(mode="json", by_alias=True),
        message=f"{len(sources)} sources; core text: {sources[0].source.title}",
        warnings=warnings,
    )
