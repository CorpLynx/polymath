"""Stage 7, critic: a separate model call reviews the draft against the critic checklist, with the package
checker's findings attached. Beside it, a fact check works through each module 1 lesson and the gate pool on
its own (answer keys, solutions, calculations, counts, quoted texts, claims), because a whole-module review
misses those; in later rounds only rewritten items are checked again.

Blocking issues (blockers and major ones) go back for up to two rounds: issues about a module 1 lesson or its
quiz, cards or rubric rewrite that lesson; issues about the gate rewrite the gate pool; anything else
(modules, objectives, later lessons, the course as a whole) patches the outline, then rewrites the module 1
lessons the patch changed. What's still open after two rounds becomes a build-report warning.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass
from typing import Any

from app.package_check import PackageReport, check_package
from app.pipeline.context import BuildContext, StageResult
from app.pipeline.stages.brief import BriefOutput
from app.pipeline.stages.outline import revise_outline
from app.pipeline.stages.package import assemble
from app.pipeline.stages.verify_rank import Verified
from app.pipeline.stages.write_module import ModuleContent, lesson_excerpts, write_module
from app.schemas.base import APIModel
from app.schemas.pipeline import (
    CriticFollowUpReport,
    CriticIssue,
    CriticReport,
    FactCheckReport,
    FactIssue,
    ObjectiveGraph,
    Outline,
)

MAX_ROUNDS = 2
MAX_LEFTOVER_WARNINGS = 10
MAX_VALIDATOR_WARNINGS = 40
PARALLEL_FACT_CHECKS = 4
GATE = "gate"

# The source fields the critic reads, and the ones it's deliberately not sent (it checks citations and
# licenses by id, title, kind and section names; it never opens a link). Every Source field is in one of the
# two, so a new field has to be placed on purpose (tests/test_pipeline_stages.py).
CRITIC_SOURCE_FIELDS = ("id", "title", "kind", "access", "license", "is_core", "sections")
CRITIC_SOURCE_LEFT_OUT = ("authors", "url", "provider", "section_urls", "ai_summary")


class CriticRound(APIModel):
    """What one review found and what it caused, as counts only (no issue text), for cost reports."""

    round: int  # 1 for the first review
    scope: str = "full"  # "changes" for a follow-up review
    issues: int = 0
    blocking: int = 0
    resolved: int = 0  # earlier issues the follow-up review found fixed
    fact_checks: int = 0  # lessons and gate pools fact-checked this round
    accuracy_issues: int = 0  # mistakes the fact checks found this round
    kinds: dict[str, int] = {}
    severities: dict[str, int] = {}
    targets: dict[str, int] = {}  # "lesson", "gate" or "outline"
    outline_revised: bool = False
    lessons_rewritten: int = 0
    gate_rewritten: bool = False


class CriticOutput(APIModel):
    outline: Outline
    module: ModuleContent
    rounds: int = 0
    leftover: list[CriticIssue] = []
    summary: str = ""
    # Lessons whose wording-only rewrite changed citations, code or answers, so the earlier draft was kept.
    rejected_repairs: list[str] = []
    round_stats: list[CriticRound] = []


@dataclass
class Reviewed:
    """What the previous review saw and the blocking issues it raised, for the follow-up review."""

    content: ModuleContent
    issues: list[CriticIssue]


def critic_sources(verified: Verified) -> list[dict[str, Any]]:
    """The sources as the critic reads them: CRITIC_SOURCE_FIELDS only."""
    fields = set(CRITIC_SOURCE_FIELDS)
    return [v.source.model_dump(mode="json", by_alias=True, include=fields) for v in verified.sources]


def grouped_findings(findings: PackageReport) -> dict[str, dict[str, list[str]]]:
    """The validator's findings grouped by the item they're about ("lesson 'm1-l2'"), each listed once."""

    def group(lines: list[str]) -> dict[str, list[str]]:
        items: dict[str, list[str]] = {}
        for line in lines:
            item, sep, message = line.partition(": ")
            key, text = (item, message) if sep else ("course", line)
            if text not in items.setdefault(key, []):
                items[key].append(text)
        return items

    return {"errors": group(findings.errors), "warnings": group(findings.warnings[:MAX_VALIDATOR_WARNINGS])}


def fact_issue(found: FactIssue, key: str, outline: Outline) -> CriticIssue:
    """A fact-check finding as a reviewer issue, always routed to the item that was checked (a stray id
    would otherwise send it to the outline)."""
    issue = CriticIssue(
        item_id=found.item_id,
        severity=found.severity,
        kind="accuracy",
        part=found.part,
        problem=f'{found.problem} Wrong text: "{found.quote}"',
        fix=found.correction,
    )
    if target(issue, outline) != key:
        issue.item_id = f"{outline.modules[0].id}-gate" if key == GATE else key
    return issue


async def fact_check(
    ctx: BuildContext, outline: Outline, content: ModuleContent, only: set[str] | None = None
) -> dict[str, list[CriticIssue]]:
    """Fact-checks module 1's written lessons and its gate pool (or just the ones in `only`), one focused
    call each, and returns the issues per lesson id (and "gate")."""
    b = ctx.output("brief", BriefOutput)
    graph = outline.reword(ctx.output("curriculum_map", ObjectiveGraph))
    module = assemble(ctx, outline, content).modules[0]
    objectives = graph.by_id()
    shared = {
        "level": b.brief.level,
        "goal": b.brief.goal,
        "objectives": [
            objectives[o].to_objective() for o in outline.modules[0].objective_ids if o in objectives
        ],
        "sources": critic_sources(ctx.output("verify_rank", Verified)),
    }
    items: list[tuple[str, str, Any]] = [
        (lesson.id, "one lesson", lesson) for lesson in module.lessons if lesson.body_markdown
    ]
    if module.gate_quiz is not None:
        items.append((GATE, "the module's gate quiz pool", module.gate_quiz))
    if only is not None:
        items = [item for item in items if item[0] in only]
    gate = asyncio.Semaphore(PARALLEL_FACT_CHECKS)

    refs = {les.id: les.source_refs for les in outline.modules[0].lessons}

    async def one(key: str, kind: str, item: Any) -> tuple[str, list[CriticIssue]]:
        async with gate:
            source_text = await lesson_excerpts(ctx, refs.get(key, []))  # the gate pool cites nothing
            report = await ctx.structured(
                "fact_check",
                {**shared, "source_text": source_text, "item_kind": kind, "item": item},
                FactCheckReport,
            )
        return key, [fact_issue(found, key, outline) for found in report.issues]

    return dict(await asyncio.gather(*(one(*item) for item in items)))


def changed_items(before: ModuleContent, after: ModuleContent) -> set[str]:
    """Lesson ids (and "gate") whose content differs between two versions of module 1."""
    old = {c.lesson_id: c for c in before.lessons}
    changed = {c.lesson_id for c in after.lessons if old.get(c.lesson_id) != c}
    return changed | ({GATE} if before.gate_quiz != after.gate_quiz else set())


def count_round(number: int, report: CriticReport, outline: Outline) -> CriticRound:
    def kind_of_target(issue: CriticIssue) -> str:
        where = target(issue, outline)
        return where if where in ("gate", "outline") else "lesson"

    return CriticRound(
        round=number,
        issues=len(report.issues),
        blocking=len(report.blocking()),
        kinds=dict(Counter(issue.kind for issue in report.issues)),
        severities=dict(Counter(issue.severity for issue in report.issues)),
        targets=dict(Counter(kind_of_target(issue) for issue in report.issues)),
    )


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


async def review(
    ctx: BuildContext, outline: Outline, content: ModuleContent, previous: Reviewed | None = None
) -> CriticReport:
    """The first review (the `critic` prompt) reads the whole draft. A follow-up review
    (`critic_followup`, when `previous` is set) reads the whole outline, the earlier issues, and only the
    lessons and gate that were rewritten since or that an earlier issue is about (a rewrite can be rejected
    and leave a lesson as it was), and reports which issues are fixed. They're separate prompts so the first
    review's text is the one the style eval and earlier builds measured."""
    b = ctx.output("brief", BriefOutput)
    graph = outline.reword(ctx.output("curriculum_map", ObjectiveGraph))
    verified = ctx.output("verify_rank", Verified)
    pkg = assemble(ctx, outline, content)
    lessons, gate = pkg.modules[0].lessons, pkg.modules[0].gate_quiz
    shared = {
        "level": b.brief.level,
        "goal": b.brief.goal,
        "brief": b.brief,
        "objectives": graph,
        "sources": critic_sources(verified),
        "validator_report": grouped_findings(check_package(pkg)),
    }
    if previous is None:
        draft = {"outline": outline, "module1": lessons, "module1Gate": gate}
        return await ctx.structured("critic", {**shared, "draft": draft}, CriticReport)
    before = {c.lesson_id: c for c in previous.content.lessons}
    named = {target(issue, outline) for issue in previous.issues}
    shown = {c.lesson_id for c in content.lessons if before.get(c.lesson_id) != c} | named
    gate_shown = content.gate_quiz != previous.content.gate_quiz or "gate" in named
    draft = {
        "outline": outline,
        "lessons": [lesson for lesson in lessons if lesson.id in shown],
        "gate": gate if gate_shown else None,
        "unchanged": [{"id": les.id, "title": les.title} for les in lessons if les.id not in shown],
    }
    earlier = [
        {"ref": f"p{n}", **issue.model_dump(mode="json", by_alias=True)}
        for n, issue in enumerate(previous.issues, start=1)
    ]
    return await ctx.structured(
        "critic_followup", {**shared, "draft": draft, "previous_issues": earlier}, CriticFollowUpReport
    )


async def _no_checks() -> dict[str, list[CriticIssue]]:
    return {}


async def run(ctx: BuildContext) -> StageResult:
    try:
        return await _run(ctx)
    finally:
        ctx.round = 0


async def _run(ctx: BuildContext) -> StageResult:
    outline = ctx.output("outline", Outline)
    content = ctx.output("write_module", ModuleContent)
    rounds = 0
    report = CriticReport()
    leftover: list[CriticIssue] = []
    rejected: list[str] = []
    stats: list[CriticRound] = []
    previous: Reviewed | None = None
    # The fact checks' open issues per lesson id (and "gate"), and the content they last checked. Only items
    # rewritten since are checked again; the others keep their open issues.
    open_facts: dict[str, list[CriticIssue]] = {}
    fact_checked: ModuleContent | None = None
    for attempt in range(MAX_ROUNDS + 1):
        # A round is one review plus the rewrites it causes; its model calls carry the round number.
        ctx.round = attempt + 1
        await ctx.say("Reviewing the draft" if attempt == 0 else f"Reviewing the fixes (round {attempt})")
        recheck = None if fact_checked is None else changed_items(fact_checked, content)
        report, found = await asyncio.gather(
            review(ctx, outline, content, previous),
            fact_check(ctx, outline, content, recheck) if recheck is None or recheck else _no_checks(),
        )
        fact_checked = content
        current = {les.id for les in outline.modules[0].lessons} | {GATE}
        open_facts = {k: v for k, v in {**open_facts, **found}.items() if k in current}
        new_facts = [issue for issues in found.values() for issue in issues]
        stats.append(count_round(ctx.round, CriticReport(issues=[*report.issues, *new_facts]), outline))
        stats[-1].scope = "full" if previous is None else "changes"
        stats[-1].resolved = len(report.resolved) if isinstance(report, CriticFollowUpReport) else 0
        stats[-1].fact_checks, stats[-1].accuracy_issues = len(found), len(new_facts)
        if ctx.review_log is not None:
            ctx.review_log.append(
                {
                    "round": ctx.round,
                    "prompt": "critic" if previous is None else "critic_followup",
                    "issues": [issue.model_dump(mode="json", by_alias=True) for issue in report.issues],
                    "resolved": report.resolved if isinstance(report, CriticFollowUpReport) else [],
                }
            )
        if ctx.review_log is not None and found:
            ctx.review_log.append(
                {
                    "round": ctx.round,
                    "prompt": "fact_check",
                    "issues": [issue.model_dump(mode="json", by_alias=True) for issue in new_facts],
                    "resolved": [],
                }
            )
        # The critic's follow-up sees its own issues; the fact checks own theirs and check again what changed.
        # Every fact-check finding is fixed, minor ones too: a wrong step that the lesson later corrects is
        # still wrong, and accuracy is the point of a course.
        critic_blocking = report.blocking()
        blocking = [*critic_blocking, *(issue for issues in open_facts.values() for issue in issues)]
        stats[-1].blocking = len(blocking)
        previous = Reviewed(content=content, issues=critic_blocking)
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
        # Notes that name exact text (wording, fact-check findings) are fixed with a patch, unless the outline
        # patch changed the lesson too, which needs a whole rewrite.
        patchable = {where for where, k in kinds.items() if k <= {"style", "accuracy"}} - {"outline", GATE}
        if "outline" in by_target:
            await ctx.say(f"Revising the outline (round {rounds})")
            revised = await revise_outline(ctx, outline, by_target["outline"])
            patchable -= to_rewrite(outline, revised, set())
            redo = to_rewrite(outline, revised, noted)
            outline = revised
            stats[-1].outline_revised = True
        else:
            redo = noted
        stats[-1].lessons_rewritten = len(redo - {"gate"})
        stats[-1].gate_rewritten = "gate" in redo
        if not redo:
            continue  # the outline patch left module 1 as it was
        await ctx.say(f"Fixing {len(redo)} parts of module 1 (round {rounds})")
        content = await write_module(
            ctx,
            outline,
            notes=by_target,
            only=redo,
            previous=content,
            style_only=style_only,
            rejected=rejected,
            patchable=patchable,
        )
    output = CriticOutput(
        outline=outline,
        module=content,
        rounds=rounds,
        leftover=leftover,
        summary=report.summary,
        rejected_repairs=rejected,
        round_stats=stats,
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
