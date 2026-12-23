"""Stage 6, write module 1: every lesson's body, quiz, cards and rubric, then the module's gate question pool.

Lessons are written a few at a time. Each reply is checked the way `package_check` will check the finished
package (lesson format, citations, objectives, quiz answers, cloze syntax, rubrics), so problems go back to
the writer in its one repair call instead of failing the build at the end. The server assigns every quiz,
question, card and rubric id, so ids are unique across the package whatever the model wrote.
"""

from __future__ import annotations

import asyncio
from typing import Any

from app.package_check import PackageReport, check_lesson, check_quiz
from app.pipeline.context import BuildContext, StageResult
from app.pipeline.stages.brief import BriefOutput
from app.pipeline.stages.verify_rank import Verified
from app.providers.structured import Check
from app.schemas.base import APIModel
from app.schemas.course_package import Quiz
from app.schemas.pipeline import LessonContent, ObjectiveGraph, Outline, OutlineLesson, OutlineModule

PARALLEL_LESSONS = 3
MIN_GATE, MAX_GATE = 8, 15


class ModuleContent(APIModel):
    lessons: list[LessonContent]
    gate_quiz: Quiz


def gate_size(objectives: int) -> int:
    """Questions a gate attempt draws: two per objective, within 8-15. The pool holds twice as many."""
    return min(MAX_GATE, max(MIN_GATE, 2 * objectives))


def renumber_lesson(content: LessonContent, lesson_id: str) -> LessonContent:
    quiz = content.quiz.model_copy(
        update={
            "id": f"{lesson_id}-quiz",
            "kind": "lesson",
            "question_count": None,
            "questions": [
                q.model_copy(update={"id": f"{lesson_id}-q{n}"})
                for n, q in enumerate(content.quiz.questions, start=1)
            ],
        }
    )
    cards = [c.model_copy(update={"id": f"{lesson_id}-c{n}"}) for n, c in enumerate(content.cards, start=1)]
    rubric = (
        [r.model_copy(update={"id": f"{lesson_id}-r{n}"}) for n, r in enumerate(content.rubric, start=1)]
        if content.rubric
        else None
    )
    return content.model_copy(update={"lesson_id": lesson_id, "quiz": quiz, "cards": cards, "rubric": rubric})


def renumber_gate(quiz: Quiz, module_id: str, count: int) -> Quiz:
    return quiz.model_copy(
        update={
            "id": f"{module_id}-gate",
            "kind": "gate",
            "question_count": count,
            "questions": [
                q.model_copy(update={"id": f"{module_id}-g{n}"})
                for n, q in enumerate(quiz.questions, start=1)
            ],
        }
    )


def lesson_check(lesson: OutlineLesson, objectives: set[str], source_ids: set[str]) -> Check[LessonContent]:
    def check(content: LessonContent) -> list[str]:
        written = renumber_lesson(content, lesson.id).apply_to(lesson.to_lesson())
        report = PackageReport()
        check_lesson(written, objectives, source_ids, True, report, where="the module")
        if lesson.kind != "critique" and content.rubric:
            report.errors.append("rubric must be null: this isn't a critique lesson")
        return report.errors

    return check


def gate_check(module_id: str, objectives: set[str], count: int) -> Check[Quiz]:
    def check(quiz: Quiz) -> list[str]:
        gate = renumber_gate(quiz, module_id, count)
        report = PackageReport()
        check_quiz(gate, "gate", objectives, report)
        problems = report.errors
        covered = {q.objective_id for q in gate.questions}
        problems += [f"objective {oid} has no question" for oid in sorted(objectives - covered)]
        if len(gate.questions) < 2 * count:
            problems.append(f"write {2 * count} questions, not {len(gate.questions)}")
        return problems

    return check


def module_for_prompt(module: OutlineModule) -> dict[str, Any]:
    return {
        "id": module.id,
        "title": module.title,
        "summary": module.summary,
        "objectiveIds": module.objective_ids,
        "lessons": [
            {"id": lesson.id, "kind": lesson.kind, "title": lesson.title} for lesson in module.lessons
        ],
    }


def lesson_sources(lesson: OutlineLesson, verified: Verified) -> list[dict[str, Any]]:
    """The sources a lesson may cite: the ones it references, plus the core text."""
    wanted = {ref.source_id for ref in lesson.source_refs}
    return [
        {
            "id": v.source.id,
            "title": v.source.title,
            "authors": v.source.authors,
            "kind": v.source.kind,
            "url": v.source.url,
            "license": v.source.license,
            "access": v.source.access,
            "isCore": v.source.is_core,
            "parts": v.source.sections[:60],
            "referencedParts": [ref.locator for ref in lesson.source_refs if ref.source_id == v.source.id],
        }
        for v in verified.sources
        if v.source.id in wanted or v.source.is_core
    ]


async def write_lesson(
    ctx: BuildContext, outline: Outline, module: OutlineModule, lesson: OutlineLesson, notes: list[str]
) -> LessonContent:
    b = ctx.output("brief", BriefOutput)
    graph = ctx.output("curriculum_map", ObjectiveGraph)
    verified = ctx.output("verify_rank", Verified)
    objectives = graph.by_id()
    content = await ctx.structured(
        "lesson_writer",
        {
            "level": b.brief.level,
            "goal": b.brief.goal,
            "language": b.brief.language,
            "course_title": outline.title,
            "module": module_for_prompt(module),
            "lesson": lesson,
            "objectives": [objectives[o].to_objective() for o in module.objective_ids if o in objectives],
            "sources": lesson_sources(lesson, verified),
            "revision_notes": notes,
        },
        LessonContent,
        check=lesson_check(lesson, set(module.objective_ids), {v.source.id for v in verified.sources}),
    )
    return renumber_lesson(content, lesson.id)


async def write_gate(ctx: BuildContext, module: OutlineModule, notes: list[str]) -> Quiz:
    b = ctx.output("brief", BriefOutput)
    graph = ctx.output("curriculum_map", ObjectiveGraph)
    objectives = graph.by_id()
    count = gate_size(len(module.objective_ids))
    quiz = await ctx.structured(
        "gate_quiz",
        {
            "level": b.brief.level,
            "goal": b.brief.goal,
            "language": b.brief.language,
            "question_count": str(count),
            "pool_size": str(2 * count),
            "module": module_for_prompt(module),
            "objectives": [objectives[o].to_objective() for o in module.objective_ids if o in objectives],
            "lessons": [
                {"id": les.id, "title": les.title, "summary": les.summary, "objectiveIds": les.objective_ids}
                for les in module.lessons
            ],
            "revision_notes": notes,
        },
        Quiz,
        check=gate_check(module.id, set(module.objective_ids), count),
    )
    return renumber_gate(quiz, module.id, count)


async def write_module(
    ctx: BuildContext,
    outline: Outline,
    notes: dict[str, list[str]] | None = None,
    only: set[str] | None = None,
    previous: ModuleContent | None = None,
) -> ModuleContent:
    """Writes module 1. With `only`, rewrites just those lesson ids (and "gate"), keeping the rest of
    `previous`. `notes` holds reviewer notes per lesson id (and "gate")."""
    notes = notes or {}
    module = outline.modules[0]
    kept = {c.lesson_id: c for c in previous.lessons} if previous else {}
    todo = [les for les in module.lessons if only is None or les.id in only or les.id not in kept]
    gate = asyncio.Semaphore(PARALLEL_LESSONS)
    done = 0

    async def one(lesson: OutlineLesson) -> LessonContent:
        nonlocal done
        async with gate:
            content = await write_lesson(ctx, outline, module, lesson, notes.get(lesson.id, []))
        done += 1
        await ctx.say(f"Wrote lesson {done} of {len(todo)}")
        return content

    written = {c.lesson_id: c for c in await asyncio.gather(*(one(les) for les in todo))}
    lessons = [written.get(les.id) or kept[les.id] for les in module.lessons]
    if previous is not None and only is not None and "gate" not in only:
        gate_quiz = previous.gate_quiz  # it's written from the outline, so rewritten lessons don't change it
    else:
        await ctx.say("Writing the module's gate quiz")
        gate_quiz = await write_gate(ctx, module, notes.get("gate", []))
    return ModuleContent(lessons=lessons, gate_quiz=gate_quiz)


async def run(ctx: BuildContext) -> StageResult:
    outline = ctx.output("outline", Outline)
    content = await write_module(ctx, outline)
    count = content.gate_quiz.question_count
    return StageResult(
        content.model_dump(mode="json", by_alias=True),
        message=f"{len(content.lessons)} lessons and a {count}-question gate",
    )
