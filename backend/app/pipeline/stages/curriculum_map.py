"""Stage 2, curriculum map: learning objectives with Bloom levels and a prerequisite graph.

What the learner already knows (placement results, prior knowledge, objectives mastered in the previous
course) goes to the model so it can leave those out; objectives the placement check showed as known are also
dropped afterwards if the model kept them.
"""

from __future__ import annotations

from typing import Any

from app.pipeline.context import BuildContext, StageError, StageResult
from app.pipeline.stages.brief import ARCHETYPE_NAMES, BriefOutput
from app.schemas.intake import Brief
from app.schemas.pipeline import ObjectiveGraph

MIN_OBJECTIVES = 3
MASTERED = 0.8


def known(brief: Brief) -> dict[str, Any]:
    previous = brief.previous_course
    return {
        "placementKnownObjectiveIds": list(brief.placement.known_objective_ids) if brief.placement else [],
        "priorKnowledge": list(brief.prior_knowledge),
        "previousCourseMastered": [o.text for o in previous.objectives if o.mastery >= MASTERED]
        if previous
        else [],
    }


def graph_problems(graph: ObjectiveGraph) -> list[str]:
    problems = graph.issues()
    if len(graph.objectives) < MIN_OBJECTIVES:
        problems.append(f"write at least {MIN_OBJECTIVES} objectives")
    problems += [f"{o.id}: needs a cluster" for o in graph.objectives if not o.cluster.strip()]
    return problems


def drop_known(graph: ObjectiveGraph, known_ids: set[str]) -> ObjectiveGraph:
    if not known_ids & {o.id for o in graph.objectives}:
        return graph
    kept = [
        o.model_copy(update={"prereq_ids": [p for p in o.prereq_ids if p not in known_ids]})
        for o in graph.objectives
        if o.id not in known_ids
    ]
    return ObjectiveGraph(objectives=kept)


async def run(ctx: BuildContext) -> StageResult:
    b = ctx.output("brief", BriefOutput)
    known_items = known(b.brief)
    graph = await ctx.structured(
        "curriculum_map",
        {
            "level": b.brief.level,
            "goal": b.brief.goal,
            "archetype": f"{ARCHETYPE_NAMES[b.archetype]} ({b.special_handling})",
            "brief": b.brief,
            "known": known_items,
        },
        ObjectiveGraph,
        check=graph_problems,
    )
    graph = drop_known(graph, set(known_items["placementKnownObjectiveIds"]))
    if len(graph.objectives) < MIN_OBJECTIVES:
        raise StageError("The learner already knows nearly everything this course would teach.")
    clusters = len(graph.clusters())
    return StageResult(
        graph.model_dump(mode="json", by_alias=True),
        message=f"{len(graph.objectives)} objectives in {clusters} groups",
    )
