"""Stage 3, discover sources: query every source adapter in parallel, once for the whole course (to find a
core text) and once per objective cluster, and keep 10-30 candidates per cluster.

Adapters never raise here (`guarded`): one that fails or times out just contributes nothing.
"""

from __future__ import annotations

import asyncio

from app.pipeline.context import BuildContext, StageError, StageResult
from app.pipeline.stages.brief import BriefOutput
from app.schemas.base import APIModel
from app.schemas.pipeline import ObjectiveGraph
from app.sources.base import SourceCandidate, SourceQuery
from app.sources.cache import guarded

MAX_PER_CLUSTER = 30
RESULTS_PER_QUERY = 10
MAX_TERMS = 8
PARALLEL_SEARCHES = 8
COURSE = "(whole course)"


class ClusterHits(APIModel):
    cluster: str
    candidate_ids: list[str] = []


class Discovered(APIModel):
    candidates: list[SourceCandidate]
    clusters: list[ClusterHits]


def queries(b: BriefOutput, graph: ObjectiveGraph) -> list[tuple[str, SourceQuery]]:
    brief = b.brief

    def query(terms: list[str]) -> SourceQuery:
        return SourceQuery(
            topic=brief.topic,
            terms=terms,
            level=brief.level,
            language=brief.language,
            formats=brief.formats,
            max_results=RESULTS_PER_QUERY,
        )

    found = [(COURSE, query([]))]
    for cluster, objectives in graph.clusters().items():
        terms = list(dict.fromkeys([cluster, *(t for o in objectives for t in o.search_terms)]))
        found.append((cluster, query(terms[:MAX_TERMS])))
    return found


async def run(ctx: BuildContext) -> StageResult:
    b = ctx.output("brief", BriefOutput)
    graph = ctx.output("curriculum_map", ObjectiveGraph)
    gate = asyncio.Semaphore(PARALLEL_SEARCHES)
    planned = queries(b, graph)

    async def search(query: SourceQuery, adapter_index: int) -> list[SourceCandidate]:
        adapter = ctx.adapters[adapter_index]
        async with gate:
            return await guarded(adapter.name, adapter.search(query, ctx.http, ctx.cache))

    await ctx.say(f"Searching {len(ctx.adapters)} kinds of sources")
    results = await asyncio.gather(
        *(search(query, i) for _, query in planned for i in range(len(ctx.adapters)))
    )
    by_id: dict[str, SourceCandidate] = {}
    hits: dict[str, list[str]] = {}
    per_query = len(ctx.adapters)
    for index, (cluster, _) in enumerate(planned):
        ids = hits.setdefault(cluster, [])
        for found in results[index * per_query : (index + 1) * per_query]:
            for candidate in found:
                by_id.setdefault(candidate.id, candidate)
                if candidate.id not in ids and len(ids) < MAX_PER_CLUSTER:
                    ids.append(candidate.id)
    if not by_id:
        raise StageError("No sources could be found for this topic.")
    warnings = [
        f"No sources turned up for “{cluster}”; its lessons will lean on the course's main texts."
        for cluster, ids in hits.items()
        if cluster != COURSE and not ids
    ]
    output = Discovered(
        candidates=list(by_id.values()),
        clusters=[ClusterHits(cluster=c, candidate_ids=ids) for c, ids in hits.items()],
    )
    providers = len({c.provider for c in by_id.values()})
    return StageResult(
        output.model_dump(mode="json", by_alias=True),
        message=f"{len(by_id)} candidates from {providers} providers",
        warnings=warnings,
    )
