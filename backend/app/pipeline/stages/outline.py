"""Stage 5, outline: modules and lessons, each tied to objectives and source references.

The server checks what the package and the app depend on before accepting an outline: known ids only, 4-12
modules, every objective taught, lesson objectives belong to their module, prerequisites come first, a
capstone last, and lessons of 10-30 minutes. The critic stage calls `write_outline` again with reviewer notes.
"""

from __future__ import annotations

from typing import Any

from app.package_check import GATE_MINUTES
from app.pipeline.context import BuildContext, StageResult
from app.pipeline.stages.brief import ARCHETYPE_NAMES, BriefOutput
from app.pipeline.stages.verify_rank import Verified
from app.schemas.pipeline import ObjectiveGraph, Outline

MIN_MODULES, MAX_MODULES = 4, 12
MIN_MINUTES, MAX_MINUTES = 10, 30


def outline_problems(graph: ObjectiveGraph, source_ids: set[str], video_ids: set[str] | None = None) -> Any:
    """With `video_ids`, watch lessons must reference one of those video sources."""
    objectives = graph.by_id()

    def check(outline: Outline) -> list[str]:
        problems = outline.issues(set(objectives), source_ids)
        if not MIN_MODULES <= len(outline.modules) <= MAX_MODULES:
            problems.append(f"write {MIN_MODULES} to {MAX_MODULES} modules, not {len(outline.modules)}")
        first_module: dict[str, int] = {}
        for index, module in enumerate(outline.modules):
            for oid in module.objective_ids:
                first_module.setdefault(oid, index)
            taught = {oid for lesson in module.lessons for oid in lesson.objective_ids}
            problems += [
                f"{module.id}: no lesson teaches objective {oid}"
                for oid in module.objective_ids
                if oid in objectives and oid not in taught
            ]
            for lesson in module.lessons:
                problems += [
                    f"{lesson.id}: objective {oid} isn't one of {module.id}'s objectiveIds"
                    for oid in lesson.objective_ids
                    if oid not in module.objective_ids
                ]
                if (
                    video_ids is not None
                    and lesson.kind == "watch"
                    and not any(ref.source_id in video_ids for ref in lesson.source_refs)
                ):
                    problems.append(
                        f"{lesson.id}: a watch lesson must reference one of the video sources"
                        + ("" if video_ids else "; there are none, so give it another kind")
                    )
                if not MIN_MINUTES <= lesson.est_minutes <= MAX_MINUTES:
                    problems.append(f"{lesson.id}: estMinutes must be 10 to 25, not {lesson.est_minutes}")
            if module.is_capstone and index != len(outline.modules) - 1:
                problems.append(f"{module.id}: only the last module is the capstone")
        problems += [
            f"rewordedObjectives: {w.id} isn't an objective"
            for w in outline.reworded_objectives
            if w.id not in objectives
        ]
        if outline.modules and not outline.modules[-1].is_capstone:
            problems.append("the last module must be a capstone with isCapstone true")
        problems += [f"objective {oid} isn't in any module" for oid in objectives if oid not in first_module]
        for oid, index in first_module.items():
            for prereq in objectives[oid].prereq_ids if oid in objectives else []:
                if first_module.get(prereq, -1) > index:
                    problems.append(f"{oid} is taught before its prerequisite {prereq}")
        return problems

    return check


def course_minutes(outline: Outline) -> int:
    """Lesson time plus each module's gate, as the app's progress math counts it."""
    return outline.lesson_minutes() + GATE_MINUTES * len(outline.modules)


def _hours(minutes: int) -> str:
    text = f"{minutes / 60:.1f}".removesuffix(".0")
    return f"{text} hour" if text == "1" else f"{text} hours"


def hours_warning(outline: Outline, available: int | None) -> str | None:
    minutes = course_minutes(outline)
    if available is None or minutes <= available:
        return None
    return (
        f"The lessons need about {_hours(minutes)}, more than the {_hours(available)} you have before your "
        "target date. Study a little longer each day or move the date."
    )


def sources_for_prompt(verified: Verified) -> list[dict[str, Any]]:
    return [
        {
            "id": v.source.id,
            "title": v.source.title,
            "kind": v.source.kind,
            "access": v.source.access,
            "license": v.source.license,
            "isCore": v.source.is_core,
            "role": v.role,
            "parts": v.source.sections[:60],
            "partsByObjective": [loc.model_dump(by_alias=True) for loc in v.locators],
        }
        for v in verified.sources
    ]


async def write_outline(ctx: BuildContext, revision_notes: list[str]) -> Outline:
    b = ctx.output("brief", BriefOutput)
    graph = ctx.output("curriculum_map", ObjectiveGraph)
    verified = ctx.output("verify_rank", Verified)
    available = "no target date" if b.minutes_available is None else str(b.minutes_available)
    return await ctx.structured(
        "outline",
        {
            "level": b.brief.level,
            "goal": b.brief.goal,
            "archetype": f"{ARCHETYPE_NAMES[b.archetype]} ({b.special_handling})",
            "lesson_mix": b.lesson_mix,
            "daily_minutes": str(b.brief.daily_minutes),
            "available_minutes": available,
            "brief": b.brief,
            "objectives": graph,
            "sources": sources_for_prompt(verified),
            "revision_notes": revision_notes,
        },
        Outline,
        check=outline_problems(
            graph,
            {v.source.id for v in verified.sources},
            {v.source.id for v in verified.sources if v.source.kind == "video"},
        ),
    )


async def run(ctx: BuildContext) -> StageResult:
    b = ctx.output("brief", BriefOutput)
    outline = await write_outline(ctx, [])
    warning = hours_warning(outline, b.minutes_available)
    lessons = sum(len(m.lessons) for m in outline.modules)
    return StageResult(
        outline.model_dump(mode="json", by_alias=True),
        message=f"{len(outline.modules)} modules, {lessons} lessons",
        warnings=[warning] if warning else [],
    )
