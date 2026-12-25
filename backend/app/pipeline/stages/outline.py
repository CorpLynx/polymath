"""Stage 5, outline: modules and lessons, each tied to objectives and source references.

The server checks what the package and the app depend on before accepting an outline: known ids only, 4-12
modules, every objective taught, lesson objectives belong to their module, prerequisites come first, a
capstone last, and lessons of 10-30 minutes. The critic stage revises it with `revise_outline`, which asks
for a patch (only the items the reviewer's notes need) and applies it here, so unchanged lessons keep their
content.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from app.package_check import GATE_MINUTES
from app.pipeline.context import BuildContext, StageError, StageResult
from app.pipeline.stages.brief import ARCHETYPE_NAMES, BriefOutput
from app.pipeline.stages.verify_rank import Verified
from app.providers.structured import Check, format_errors
from app.schemas.pipeline import (
    ObjectiveGraph,
    ObjectiveWording,
    Outline,
    OutlineLesson,
    OutlineModule,
    OutlinePatch,
    RevisionChange,
    RevisionOp,
)

MIN_MODULES, MAX_MODULES = 4, 12
MIN_MINUTES, MAX_MINUTES = 10, 30


def outline_problems(
    graph: ObjectiveGraph, source_ids: set[str], video_ids: set[str] | None = None
) -> Check[Outline]:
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
                    limits = f"{MIN_MINUTES} to {MAX_MINUTES}"
                    problems.append(f"{lesson.id}: estMinutes must be {limits}, not {lesson.est_minutes}")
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


MODULE_FIELDS = frozenset({"title", "summary", "objective_ids"})
LESSON_FIELDS = frozenset({"title", "summary", "kind", "est_minutes", "objective_ids", "source_refs"})


def _given(change: RevisionChange | None) -> dict[str, Any]:
    """The fields a patch op sets (null means unchanged)."""
    if change is None:
        return {}
    return {
        name: value for name in RevisionChange.model_fields if (value := getattr(change, name)) is not None
    }


def _camel(fields: set[str] | frozenset[str]) -> str:
    return ", ".join(sorted(RevisionChange.model_fields[f].alias or f for f in fields))


def apply_patch(outline: Outline, patch: OutlinePatch) -> tuple[Outline | None, list[str]]:
    """The outline with the patch's ops applied in order, or None and the problems (for the repair call).
    Items the patch doesn't name are copied unchanged, so their lessons keep their content."""
    patcher = _Patcher([module.model_copy(deep=True) for module in outline.modules])
    problems = [
        f"op {n} ({op.op} {op.target_id}): {problem}"
        for n, op in enumerate(patch.ops, start=1)
        if (problem := patcher.apply(op)) is not None
    ]
    if problems:
        return None, problems
    wordings = {w.id: w.text for w in outline.reworded_objectives}
    wordings.update({w.id: w.text for w in patch.reworded_objectives})
    data = outline.model_dump(by_alias=False)
    data["modules"] = [module.model_dump(by_alias=False) for module in patcher.modules]
    data["reworded_objectives"] = [ObjectiveWording(id=i, text=t) for i, t in wordings.items()]
    if patch.title and patch.title.strip():
        data["title"] = patch.title.strip()
    try:
        return Outline.model_validate(data), []
    except ValidationError as exc:
        return None, format_errors(exc)


class _Patcher:
    """Applies outline patch ops to a list of modules in place. Each method returns a problem or None."""

    def __init__(self, modules: list[OutlineModule]) -> None:
        self.modules = modules

    def apply(self, op: RevisionOp) -> str | None:
        given = _given(op.change)
        if op.op.endswith("_module") and (extra := set(given) - MODULE_FIELDS):
            return f"a module has no {_camel(extra)}"
        handler: Callable[[RevisionOp, dict[str, Any]], str | None] = getattr(self, op.op)
        return handler(op, given)

    def module(self, module_id: str | None) -> int | None:
        return next((i for i, m in enumerate(self.modules) if m.id == module_id), None)

    def lesson(self, lesson_id: str) -> tuple[int, int] | None:
        for mi, module in enumerate(self.modules):
            for li, lesson in enumerate(module.lessons):
                if lesson.id == lesson_id:
                    return mi, li
        return None

    def taken(self, item_id: str) -> bool:
        return self.module(item_id) is not None or self.lesson(item_id) is not None

    def after(self, module: OutlineModule, after_id: str | None) -> int | None:
        """Where a lesson goes in `module`: first when `after_id` is null, else after that lesson."""
        if after_id is None:
            return 0
        index = next((i for i, les in enumerate(module.lessons) if les.id == after_id), None)
        return None if index is None else index + 1

    def update_module(self, op: RevisionOp, given: dict[str, Any]) -> str | None:
        if (index := self.module(op.target_id)) is None:
            return f"there is no module {op.target_id}"
        self.modules[index] = self.modules[index].model_copy(update=given)
        return None

    def remove_module(self, op: RevisionOp, given: dict[str, Any]) -> str | None:
        if (index := self.module(op.target_id)) is None:
            return f"there is no module {op.target_id}"
        if self.modules[index].is_capstone:
            return "the capstone module can't be removed"
        del self.modules[index]
        return None

    def add_module(self, op: RevisionOp, given: dict[str, Any]) -> str | None:
        if self.taken(op.target_id):
            return f"the id {op.target_id} is already used"
        if missing := MODULE_FIELDS - set(given):
            return f"a new module needs {_camel(missing)}"
        position = 0
        if op.after_id is not None:
            if (after := self.module(op.after_id)) is None:
                return f"there is no module {op.after_id} to follow"
            position = after + 1
        if position == len(self.modules) and self.modules and self.modules[-1].is_capstone:
            return "new modules go before the capstone"
        # Its lessons come in later add_lesson ops; the finished outline is validated as a whole.
        new = OutlineModule.model_construct(id=op.target_id, lessons=[], is_capstone=False, **given)
        self.modules.insert(position, new)
        return None

    def update_lesson(self, op: RevisionOp, given: dict[str, Any]) -> str | None:
        if (found := self.lesson(op.target_id)) is None:
            return f"there is no lesson {op.target_id}"
        mi, li = found
        try:
            lesson = OutlineLesson.model_validate(
                {**self.modules[mi].lessons[li].model_dump(by_alias=False), **given}
            )
        except ValidationError as exc:
            return "; ".join(format_errors(exc))
        self.modules[mi].lessons[li] = lesson
        return None

    def remove_lesson(self, op: RevisionOp, given: dict[str, Any]) -> str | None:
        if (found := self.lesson(op.target_id)) is None:
            return f"there is no lesson {op.target_id}"
        mi, li = found
        del self.modules[mi].lessons[li]
        return None

    def add_lesson(self, op: RevisionOp, given: dict[str, Any]) -> str | None:
        if self.taken(op.target_id):
            return f"the id {op.target_id} is already used"
        if (parent := self.module(op.parent_id)) is None:
            return f"there is no module {op.parent_id} to add it to"
        if missing := LESSON_FIELDS - set(given):
            return f"a new lesson needs {_camel(missing)}"
        try:
            lesson = OutlineLesson(id=op.target_id, **given)
        except ValidationError as exc:
            return "; ".join(format_errors(exc))
        if (position := self.after(self.modules[parent], op.after_id)) is None:
            return f"{self.modules[parent].id} has no lesson {op.after_id} to follow"
        self.modules[parent].lessons.insert(position, lesson)
        return None

    def move_lesson(self, op: RevisionOp, given: dict[str, Any]) -> str | None:
        if (found := self.lesson(op.target_id)) is None:
            return f"there is no lesson {op.target_id}"
        if (parent := self.module(op.parent_id)) is None:
            return f"there is no module {op.parent_id} to move it to"
        if op.after_id == op.target_id:
            return "a lesson can't follow itself"
        mi, li = found
        lesson = self.modules[mi].lessons.pop(li)
        if (position := self.after(self.modules[parent], op.after_id)) is None:
            self.modules[mi].lessons.insert(li, lesson)
            return f"{self.modules[parent].id} has no lesson {op.after_id} to follow"
        self.modules[parent].lessons.insert(position, lesson)
        return None


def outline_inputs(ctx: BuildContext) -> dict[str, Any]:
    """What the outline and its revisions read: the brief, objectives and sources (the cached part)."""
    b = ctx.output("brief", BriefOutput)
    available = "no target date" if b.minutes_available is None else str(b.minutes_available)
    return {
        "level": b.brief.level,
        "goal": b.brief.goal,
        "archetype": f"{ARCHETYPE_NAMES[b.archetype]} ({b.special_handling})",
        "lesson_mix": b.lesson_mix,
        "daily_minutes": str(b.brief.daily_minutes),
        "available_minutes": available,
        "brief": b.brief,
        "objectives": ctx.output("curriculum_map", ObjectiveGraph),
        "sources": sources_for_prompt(ctx.output("verify_rank", Verified)),
    }


def _outline_check(ctx: BuildContext) -> Check[Outline]:
    graph = ctx.output("curriculum_map", ObjectiveGraph)
    verified = ctx.output("verify_rank", Verified)
    return outline_problems(
        graph,
        {v.source.id for v in verified.sources},
        {v.source.id for v in verified.sources if v.source.kind == "video"},
    )


async def write_outline(ctx: BuildContext, revision_notes: list[str]) -> Outline:
    """A whole outline (stage 5)."""
    return await ctx.structured(
        "outline",
        {**outline_inputs(ctx), "revision_notes": revision_notes},
        Outline,
        check=_outline_check(ctx),
    )


async def revise_outline(ctx: BuildContext, outline: Outline, revision_notes: list[str]) -> Outline:
    """The outline after a patch that fixes the reviewer's notes. The patch is checked by applying it and
    checking the result, so its one repair call sees both kinds of problem."""
    check_outline = _outline_check(ctx)

    def check(patch: OutlinePatch) -> list[str]:
        patched, problems = apply_patch(outline, patch)
        return problems if patched is None else list(check_outline(patched))

    patch = await ctx.structured(
        "outline_revision",
        {**outline_inputs(ctx), "previous_outline": outline, "revision_notes": revision_notes},
        OutlinePatch,
        check=check,
    )
    patched, _ = apply_patch(outline, patch)
    if patched is None:  # the check above passed, so this can't happen
        raise StageError("The outline revision couldn't be applied.")
    return patched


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
