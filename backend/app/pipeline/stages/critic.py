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


def target(issue: CriticIssue, outline: Outline) -> str:
    """The module 1 lesson id the issue is about, "gate" for the gate pool, or "outline" for anything else."""
    module = outline.modules[0]
    item = issue.item_id
    if item == f"{module.id}-gate" or item.startswith(f"{module.id}-g"):
        return "gate"
    for lesson in module.lessons:
        if item == lesson.id or item.startswith(f"{lesson.id}-"):
            return lesson.id
    return "outline"


def note(issue: CriticIssue) -> str:
    return f"{issue.item_id} ({issue.kind}, {issue.severity}): {issue.problem} Fix: {issue.fix}"


async def review(ctx: BuildContext, outline: Outline, content: ModuleContent) -> CriticReport:
    b = ctx.output("brief", BriefOutput)
    graph = ctx.output("curriculum_map", ObjectiveGraph)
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
        for issue in blocking:
            by_target.setdefault(target(issue, outline), []).append(note(issue))
        if "outline" in by_target:
            await ctx.say(f"Revising the outline (round {rounds})")
            outline = await write_outline(ctx, [note(i) for i in blocking])
            content = await write_module(ctx, outline, notes=by_target)
        else:
            await ctx.say(f"Fixing {len(by_target)} parts of module 1 (round {rounds})")
            content = await write_module(ctx, outline, notes=by_target, only=set(by_target), previous=content)
    output = CriticOutput(
        outline=outline, module=content, rounds=rounds, leftover=leftover, summary=report.summary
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
