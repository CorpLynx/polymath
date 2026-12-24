"""Stage 7, critic: a separate model call reviews the draft against the critic checklist, with the package
checker's findings attached. Blocking issues (blockers and major ones) go back for up to two rounds: issues
about a module 1 lesson or its quiz, cards or rubric rewrite that lesson; issues about the gate rewrite the
gate pool; anything else (modules, objectives, later lessons, the course as a whole) rewrites the outline and
then module 1. What's still open after two rounds becomes a build-report warning.
"""

from __future__ import annotations

from typing import Any

from app.package_check import check_package
from app.pipeline.context import BuildContext, StageResult
from app.pipeline.stages.brief import BriefOutput
from app.pipeline.stages.outline import write_outline
from app.pipeline.stages.package import assemble
from app.pipeline.stages.verify_rank import Verified
from app.pipeline.stages.write_module import ModuleContent, write_module
from app.schemas.base import APIModel
from app.schemas.pipeline import CriticIssue, CriticReport, ObjectiveGraph, Outline

MAX_ROUNDS = 2
MAX_LEFTOVER_WARNINGS = 10


class CriticOutput(APIModel):
    outline: Outline
    module: ModuleContent
    rounds: int = 0
    leftover: list[CriticIssue] = []
    summary: str = ""
    # Lessons whose wording-only rewrite changed citations, code or answers, so the earlier draft was kept.
    rejected_repairs: list[str] = []


def target(issue: CriticIssue, outline: Outline) -> str:
    """The module 1 lesson id the issue is about, "gate" for the gate pool, or "outline" for anything else.
    Style issues in titles and objectives go to the outline, which writes them."""
    if issue.kind == "style" and issue.part in ("title", "objective"):
        return "outline"
    module = outline.modules[0]
    item = issue.item_id
    if item == f"{module.id}-gate" or item.startswith(f"{module.id}-g"):
        return "gate"
    for lesson in module.lessons:
        if item == lesson.id or item.startswith(f"{lesson.id}-"):
            return lesson.id
    return "outline"


def to_rewrite(before: Outline, after: Outline, noted: set[str]) -> set[str]:
    """After an outline revision: the module 1 lessons (and "gate") whose content must be written again.
    A lesson keeps its content when only its title changed and no note is about it; a reworded objective
    or a changed summary, kind, length or source rewrites it."""
    old = {les.id: les for les in before.modules[0].lessons}
    reworded = {w.id for w in after.reworded_objectives}
    module = after.modules[0]
    redo = set(noted)
    for lesson in module.lessons:
        earlier = old.get(lesson.id)
        same = earlier is not None and earlier.model_dump(exclude={"title"}) == lesson.model_dump(
            exclude={"title"}
        )
        if not same or reworded & set(lesson.objective_ids):
            redo.add(lesson.id)
    if module.objective_ids != before.modules[0].objective_ids or reworded & set(module.objective_ids):
        redo.add("gate")
    return redo


def note(issue: CriticIssue) -> str:
    return f"{issue.item_id} ({issue.kind}, {issue.severity}): {issue.problem} Fix: {issue.fix}"


async def review(ctx: BuildContext, outline: Outline, content: ModuleContent) -> CriticReport:
    b = ctx.output("brief", BriefOutput)
    graph = outline.reword(ctx.output("curriculum_map", ObjectiveGraph))
    verified = ctx.output("verify_rank", Verified)
    draft = assemble(ctx, outline, content)
    findings = check_package(draft)
    return await ctx.structured(
        "critic",
        {
            "level": b.brief.level,
            "goal": b.brief.goal,
            "brief": b.brief,
            "objectives": graph,
            "draft": {
                "outline": outline,
                "module1": [lesson for lesson in draft.modules[0].lessons],
                "module1Gate": draft.modules[0].gate_quiz,
            },
            "sources": [v.source for v in verified.sources],
            "validator_report": {"errors": findings.errors, "warnings": findings.warnings[:40]},
        },
        CriticReport,
    )


async def run(ctx: BuildContext) -> StageResult:
    outline = ctx.output("outline", Outline)
    content = ctx.output("write_module", ModuleContent)
    rounds = 0
    report = CriticReport()
    leftover: list[CriticIssue] = []
    rejected: list[str] = []
    for attempt in range(MAX_ROUNDS + 1):
        await ctx.say("Reviewing the draft" if attempt == 0 else f"Reviewing the fixes (round {attempt})")
        report = await review(ctx, outline, content)
        blocking = report.blocking()
        if not blocking:
            break
        if attempt == MAX_ROUNDS:
            leftover = blocking
            break
        rounds += 1
        by_target: dict[str, list[str]] = {}
        kinds: dict[str, set[str]] = {}
        for issue in blocking:
            where = target(issue, outline)
            by_target.setdefault(where, []).append(note(issue))
            kinds.setdefault(where, set()).add(issue.kind)
        style_only = {where for where, k in kinds.items() if k == {"style"}}
        noted = set(by_target) - {"outline"}
        if "outline" in by_target:
            await ctx.say(f"Revising the outline (round {rounds})")
            revised = await write_outline(ctx, by_target["outline"])
            redo = to_rewrite(outline, revised, noted)
            outline = revised
        else:
            redo = noted
        await ctx.say(f"Fixing {len(redo)} parts of module 1 (round {rounds})")
        content = await write_module(
            ctx,
            outline,
            notes=by_target,
            only=redo,
            previous=content,
            style_only=style_only,
            rejected=rejected,
        )
    output = CriticOutput(
        outline=outline,
        module=content,
        rounds=rounds,
        leftover=leftover,
        summary=report.summary,
        rejected_repairs=rejected,
    )
    warnings = [f"Review: {issue.problem}" for issue in leftover[:MAX_LEFTOVER_WARNINGS]]
    if not rounds and not leftover:
        message = "No problems found"
    elif leftover:
        message = f"{len(leftover)} problems left for you to check"
    else:
        message = f"Fixed what the review found ({rounds} {'round' if rounds == 1 else 'rounds'})"
    result: dict[str, Any] = output.model_dump(mode="json", by_alias=True)
    return StageResult(result, message=message, warnings=warnings)
