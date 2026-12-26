"""Stage 6, write module 1: every lesson's body, quiz, cards and rubric, then the module's gate question pool.

Lessons are written a few at a time. Each reply is checked the way `package_check` will check the finished
package (lesson format, citations, objectives, quiz answers, cloze syntax, rubrics), so problems go back to
the writer in its one repair call instead of failing the build at the end. The server assigns every quiz,
question, card and rubric id, so ids are unique across the package whatever the model wrote.
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from typing import Any

import yaml

from app.lessonformat import CITE, FENCE, KNOWN_BLOCKS
from app.package_check import PackageReport, check_lesson, check_quiz
from app.pipeline.context import BuildContext, StageResult
from app.pipeline.stages.brief import BriefOutput
from app.pipeline.stages.verify_rank import Verified
from app.providers.base import StructuredOutputInvalid
from app.providers.structured import Check
from app.schemas.base import APIModel
from app.schemas.course_package import Quiz, SourceRef
from app.schemas.pipeline import (
    LessonContent,
    LessonPatch,
    ObjectiveGraph,
    Outline,
    OutlineLesson,
    OutlineModule,
    Replacement,
)
from app.sources.excerpts import Excerpt, excerpt

log = logging.getLogger("polymath.pipeline")

PARALLEL_LESSONS = 3
MAX_LESSON_EXCERPT_CHARS = 20_000  # two full excerpts, about 5,000 tokens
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


def fenced_blocks(markdown: str) -> list[tuple[str, str]]:
    """(info word, body) of each fenced block, in order."""
    blocks: list[tuple[str, str]] = []
    lines = markdown.splitlines()
    i = 0
    while i < len(lines):
        opening = FENCE.match(lines[i])
        if not opening:
            i += 1
            continue
        marker, info = opening.group("marker"), opening.group("info").strip()
        body: list[str] = []
        i += 1
        while i < len(lines):
            closing = FENCE.match(lines[i])
            if closing and closing.group("marker")[0] == marker[0] and not closing.group("info").strip():
                break
            body.append(lines[i])
            i += 1
        blocks.append((info.split()[0] if info else "", "\n".join(body)))
        i += 1
    return blocks


def _check_answers(markdown: str) -> list[str]:
    answers = []
    for kind, body in fenced_blocks(markdown):
        if kind == "check":
            try:
                data = yaml.safe_load(body)
            except yaml.YAMLError:
                data = None
            answers.append(repr(data.get("answer")) if isinstance(data, dict) else body)
    return answers


def substance_changes(before: LessonContent, after: LessonContent) -> list[str]:
    """What a wording-only (style) rewrite must not change: citations, code blocks, check answers and the
    quiz's answer key. Empty when they all match."""
    changes = []
    cites = [
        Counter((m.group(1), (m.group(2) or "").strip()) for m in CITE.finditer(c.body_markdown))
        for c in (before, after)
    ]
    if cites[0] != cites[1]:
        changes.append("citations")
    code = [[b for b in fenced_blocks(c.body_markdown) if b[0] not in KNOWN_BLOCKS] for c in (before, after)]
    if code[0] != code[1]:
        changes.append("code blocks")
    if _check_answers(before.body_markdown) != _check_answers(after.body_markdown):
        changes.append("check answers")
    if [q.answer for q in before.quiz.questions] != [q.answer for q in after.quiz.questions]:
        changes.append("quiz answers")
    return changes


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


def module_sources(module: OutlineModule, verified: Verified) -> list[dict[str, Any]]:
    """The sources any lesson of the module may cite: the ones its lessons reference, plus the core text. The
    same for every lesson, so it's part of the prompt's cached prefix."""
    wanted = {ref.source_id for lesson in module.lessons for ref in lesson.source_refs}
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
        }
        for v in verified.sources
        if v.source.id in wanted or v.source.is_core
    ]


async def lesson_excerpts(ctx: BuildContext, refs: list[SourceRef]) -> list[dict[str, Any]]:
    """The text of the openly licensed source sections in `refs`, for the prompts' `source_text`, at most
    MAX_LESSON_EXCERPT_CHARS in all. Builds that don't fetch pages (mock builds, offline evals) get none."""
    if not ctx.verify_links:
        return []
    sources = {v.source.id: v.source for v in ctx.output("verify_rank", Verified).sources}
    wanted = list(dict.fromkeys((r.source_id, r.locator) for r in refs if r.source_id in sources))
    found: list[Excerpt | None] = await asyncio.gather(
        *(excerpt(sources[sid], loc, ctx.http, ctx.cache) for sid, loc in wanted)
    )
    kept: list[dict[str, Any]] = []
    left = MAX_LESSON_EXCERPT_CHARS
    for item in found:
        if item is None or left <= 0:
            continue
        kept.append(item.model_dump(by_alias=True, exclude={"url"}) | {"text": item.text[:left]})
        left -= len(item.text)
    return kept


def _replace_once(text: str, quote: str, replacement: str, where: str) -> tuple[str, str | None]:
    count = text.count(quote) if quote else 0
    if count != 1:
        found = "isn't in" if count == 0 else f"appears {count} times in"
        return text, f"{where}: the quote {found} it; copy it exactly, with enough words to be unique"
    return text.replace(quote, replacement), None


def _apply_replacement(content: LessonContent, r: Replacement) -> str | None:
    """Applies one replacement to `content` in place; returns a problem or None."""
    if r.target == "body":
        if r.field != "body":
            return f"body: the field must be body, not {r.field}"
        content.body_markdown, problem = _replace_once(content.body_markdown, r.quote, r.replacement, "body")
        return problem
    question = next((q for q in content.quiz.questions if q.id == r.target), None)
    card = next((c for c in content.cards if c.id == r.target), None)
    where = f"{r.target} {r.field}"
    if question is not None and r.field in ("prompt", "explanation"):
        text, problem = _replace_once(getattr(question, r.field), r.quote, r.replacement, where)
        setattr(question, r.field, text)
        return problem
    if question is not None and r.field == "options":
        options = question.options or []
        if options.count(r.quote) != 1:
            return f"{where}: quote one option's whole text exactly"
        question.options = [r.replacement if o == r.quote else o for o in options]
        return None
    if question is not None and r.field == "answer":
        if isinstance(question.answer, list):
            if question.answer.count(r.quote) != 1:
                return f"{where}: quote one of the answer's items exactly"
            question.answer = [r.replacement if a == r.quote else a for a in question.answer]
            return None
        question.answer, problem = _replace_once(question.answer, r.quote, r.replacement, where)
        return problem
    if card is not None and r.field in ("front", "back"):
        text, problem = _replace_once(getattr(card, r.field), r.quote, r.replacement, where)
        setattr(card, r.field, text)
        return problem
    if question is None and card is None:
        return f"{r.target}: there is no question or card with this id; use body for the lesson body"
    return f"{where}: a {'question' if question is not None else 'card'} has no field {r.field}"


def apply_lesson_patch(previous: LessonContent, patch: LessonPatch) -> tuple[LessonContent, list[str]]:
    """The earlier draft with the patch's replacements, in order, and any problems (for the repair call). A
    patch may not add, remove or reorder fenced blocks; the lesson checks run on the result separately."""
    content = previous.model_copy(deep=True)
    problems = [p for r in patch.replacements if (p := _apply_replacement(content, r)) is not None]
    if not problems and [b[0] for b in fenced_blocks(previous.body_markdown)] != [
        b[0] for b in fenced_blocks(content.body_markdown)
    ]:
        problems.append("the replacements add, remove or break a fenced block; keep every block's fences")
    return content, problems


async def patch_lesson(
    ctx: BuildContext,
    outline: Outline,
    module: OutlineModule,
    lesson: OutlineLesson,
    notes: list[str],
    previous: LessonContent,
) -> LessonContent:
    """The earlier draft with only the passages the notes are about replaced (lesson_patch). Raises
    StructuredOutputInvalid when no valid patch comes back; the caller then rewrites the lesson whole."""
    b = ctx.output("brief", BriefOutput)
    graph = outline.reword(ctx.output("curriculum_map", ObjectiveGraph))
    verified = ctx.output("verify_rank", Verified)
    objectives = graph.by_id()
    checks = lesson_check(lesson, set(module.objective_ids), {v.source.id for v in verified.sources})

    def check(patch: LessonPatch) -> list[str]:
        patched, problems = apply_lesson_patch(previous, patch)
        return problems or list(checks(patched))

    patch = await ctx.structured(
        "lesson_patch",
        {
            "level": b.brief.level,
            "goal": b.brief.goal,
            "language": b.brief.language,
            "course_title": outline.title,
            "module": module_for_prompt(module),
            "lesson": lesson,
            "objectives": [objectives[o].to_objective() for o in module.objective_ids if o in objectives],
            "sources": module_sources(module, verified),
            "source_text": await lesson_excerpts(ctx, lesson.source_refs),
            "previous_draft": previous,
            "revision_notes": notes,
        },
        LessonPatch,
        check=check,
    )
    patched, _ = apply_lesson_patch(previous, patch)
    return renumber_lesson(patched, lesson.id)


async def write_lesson(
    ctx: BuildContext,
    outline: Outline,
    module: OutlineModule,
    lesson: OutlineLesson,
    notes: list[str],
    previous: LessonContent | None = None,
) -> LessonContent:
    b = ctx.output("brief", BriefOutput)
    graph = outline.reword(ctx.output("curriculum_map", ObjectiveGraph))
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
            "sources": module_sources(module, verified),
            "source_text": await lesson_excerpts(ctx, lesson.source_refs),
            "revision_notes": notes,
            "previous_draft": previous if previous is not None and notes else "",
        },
        LessonContent,
        check=lesson_check(lesson, set(module.objective_ids), {v.source.id for v in verified.sources}),
    )
    return renumber_lesson(content, lesson.id)


async def write_gate(ctx: BuildContext, outline: Outline, module: OutlineModule, notes: list[str]) -> Quiz:
    b = ctx.output("brief", BriefOutput)
    graph = outline.reword(ctx.output("curriculum_map", ObjectiveGraph))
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
    style_only: set[str] | None = None,
    rejected: list[str] | None = None,
    patchable: set[str] | None = None,
) -> ModuleContent:
    """Writes module 1. With `only`, rewrites just those lesson ids (and "gate"), keeping the rest of
    `previous`; a rewrite gets its earlier draft. `notes` holds reviewer notes per lesson id (and "gate").
    For lessons in `style_only` (every note is about wording), a rewrite that changes citations, code, check
    answers or the quiz's answer key is rejected: the earlier draft stays and the lesson id goes in
    `rejected`. Lessons in `patchable` (every note names exact text: wording or a fact-check finding) are
    fixed with a patch first, and rewritten whole only when no valid patch comes back."""
    notes = notes or {}
    style_only = style_only or set()
    patchable = patchable or set()
    module = outline.modules[0]
    kept = {c.lesson_id: c for c in previous.lessons} if previous else {}
    todo = [les for les in module.lessons if only is None or les.id in only or les.id not in kept]
    gate = asyncio.Semaphore(PARALLEL_LESSONS)
    done = 0

    async def one(index: int, lesson: OutlineLesson) -> LessonContent:
        nonlocal done
        earlier = kept.get(lesson.id)
        if index and ctx.cache_warmup_seconds:
            # A cached prefix can be read only once the first response has started: let the first lesson
            # write it before the others start.
            await asyncio.sleep(ctx.cache_warmup_seconds)
        async with gate:
            content = None
            if earlier is not None and lesson.id in patchable and notes.get(lesson.id):
                try:
                    content = await patch_lesson(ctx, outline, module, lesson, notes[lesson.id], earlier)
                except StructuredOutputInvalid:
                    log.warning("lesson patch failed, rewriting", extra={"lesson": lesson.id})
            if content is None:
                content = await write_lesson(ctx, outline, module, lesson, notes.get(lesson.id, []), earlier)
        if (
            earlier is not None
            and lesson.id in style_only
            and (changed := substance_changes(earlier, content))
        ):
            log.warning("style rewrite rejected", extra={"lesson": lesson.id, "changed": changed})
            if rejected is not None:
                rejected.append(lesson.id)
            content = earlier
        done += 1
        await ctx.say(f"Wrote lesson {done} of {len(todo)}")
        return content

    written = {c.lesson_id: c for c in await asyncio.gather(*(one(i, les) for i, les in enumerate(todo)))}
    lessons = [written.get(les.id) or kept[les.id] for les in module.lessons]
    if previous is not None and only is not None and "gate" not in only:
        gate_quiz = previous.gate_quiz  # it's written from the outline, so rewritten lessons don't change it
    else:
        await ctx.say("Writing the module's gate quiz")
        gate_quiz = await write_gate(ctx, outline, module, notes.get("gate", []))
    return ModuleContent(lessons=lessons, gate_quiz=gate_quiz)


async def run(ctx: BuildContext) -> StageResult:
    outline = ctx.output("outline", Outline)
    content = await write_module(ctx, outline)
    count = content.gate_quiz.question_count
    return StageResult(
        content.model_dump(mode="json", by_alias=True),
        message=f"{len(content.lessons)} lessons and a {count}-question gate",
    )
