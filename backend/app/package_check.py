"""Integrity checks for a CoursePackage beyond what the schema can express.

Errors break the app or the learning rules (dangling references, missing gate coverage). Warnings are
quality targets from the spec (card counts, time estimates) that a critic or a person should look at.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from app.lessonformat import validate_lesson
from app.schemas.course_package import CoursePackage, Quiz

GATE_MINUTES = 10  # progress math counts each gate as 10 minutes


@dataclass
class PackageReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def check_package(pkg: CoursePackage) -> PackageReport:
    r = PackageReport()
    source_ids = {s.id for s in pkg.sources}

    ids: list[str] = [s.id for s in pkg.sources]
    for m in pkg.modules:
        ids += [m.id, *(o.id for o in m.objectives)]
        for quiz in [m.gate_quiz, *(lesson.quiz for lesson in m.lessons)]:
            if quiz:
                ids += [quiz.id, *(q.id for q in quiz.questions)]
        for lesson in m.lessons:
            ids += [lesson.id, *(c.id for c in lesson.cards), *(c.id for c in lesson.rubric or [])]
    for item_id, n in Counter(ids).items():
        if n > 1:
            r.errors.append(f"id '{item_id}' is used {n} times; every item needs a unique, stable id")

    orders = [m.order for m in pkg.modules]
    if orders != list(range(1, len(orders) + 1)):
        r.errors.append(f"module order must run 1..{len(orders)} in list order, got {orders}")

    cores = [s.id for s in pkg.sources if s.is_core]
    if len(cores) != 1:
        r.warnings.append(f"a course should have exactly one core text, found {len(cores)}")

    minutes = 0
    for m in pkg.modules:
        where = f"module '{m.id}'"
        objectives = {o.id for o in m.objectives}
        if not 3 <= len(objectives) <= 6:
            r.warnings.append(f"{where}: has {len(objectives)} objectives; the target is 3-6")
        minutes += GATE_MINUTES + sum(lesson.est_minutes for lesson in m.lessons)
        ready = m.content_status == "ready"

        for lesson in m.lessons:
            lw = f"lesson '{lesson.id}'"
            for oid in lesson.objective_ids:
                if oid not in objectives:
                    r.errors.append(f"{lw}: objective '{oid}' isn't one of {where}'s objectives")
            if not lesson.objective_ids:
                r.warnings.append(f"{lw}: isn't tied to any objective")
            if not lesson.source_refs:
                r.warnings.append(f"{lw}: has no source references")
            for ref in lesson.source_refs:
                if ref.source_id not in source_ids:
                    r.errors.append(
                        f"{lw}: source reference '{ref.source_id}' isn't in the package's sources"
                    )
            if not 10 <= lesson.est_minutes <= 30:
                r.warnings.append(f"{lw}: {lesson.est_minutes} minutes is outside 10-30")
            for card in lesson.cards:
                if card.type == "cloze" and "{{c1::" not in card.front:
                    r.errors.append(f"card '{card.id}': cloze cards need a {{{{c1::answer}}}} deletion")
            if lesson.kind == "critique" and ready and not lesson.rubric:
                r.errors.append(f"{lw}: critique lessons need a rubric")

            if not ready:
                if lesson.body_markdown is not None or lesson.cards or lesson.quiz:
                    r.errors.append(f"{lw}: pending modules ship without bodies, quizzes or cards")
                continue
            if lesson.body_markdown is None:
                r.errors.append(f"{lw}: ready modules need a lesson body")
            else:
                report = validate_lesson(
                    lesson.body_markdown,
                    source_ids=source_ids,
                    objective_ids=objectives,
                    lesson_kind=lesson.kind,
                )
                r.errors += [f"{lw}: {e}" for e in report.errors]
                r.warnings += [f"{lw}: {w}" for w in report.warnings]
            if not 5 <= len(lesson.cards) <= 12:
                r.warnings.append(f"{lw}: has {len(lesson.cards)} cards; the target is 5-12")
            if lesson.quiz is None:
                r.warnings.append(f"{lw}: has no end-of-lesson quiz")
            else:
                _check_quiz(lesson.quiz, "lesson", objectives, r)
                if not 3 <= len(lesson.quiz.questions) <= 5:
                    r.warnings.append(
                        f"{lw}: quiz has {len(lesson.quiz.questions)} questions; the target is 3-5"
                    )

        if ready:
            if m.gate_quiz is None:
                r.errors.append(f"{where}: ready modules need a gate quiz")
            else:
                _check_quiz(m.gate_quiz, "gate", objectives, r)
                gated = {q.objective_id for q in m.gate_quiz.questions}
                for oid in sorted(objectives - gated):
                    r.errors.append(f"{where}: objective '{oid}' has no gate question")
                count = m.gate_quiz.question_count
                pool = len(m.gate_quiz.questions)
                if count is None or not 8 <= count <= 15:
                    r.warnings.append(f"{where}: gate should draw 8-15 questions, got {count}")
                elif pool < 2 * count:
                    r.warnings.append(
                        f"{where}: gate pool has {pool} questions; it should be twice the {count} drawn"
                    )

    hours = pkg.course.estimated_hours
    if minutes and abs(hours * 60 - minutes) > 0.25 * minutes:
        r.warnings.append(
            f"estimated {hours} h is more than 25% away from the lessons and gates ({minutes / 60:.1f} h)"
        )
    return r


def _check_quiz(quiz: Quiz, kind: str, objectives: set[str], r: PackageReport) -> None:
    where = f"quiz '{quiz.id}'"
    if quiz.kind != kind:
        r.errors.append(f"{where}: kind is '{quiz.kind}', expected '{kind}'")
    for q in quiz.questions:
        qw = f"{where} question '{q.id}'"
        if q.objective_id not in objectives:
            r.errors.append(f"{qw}: objective '{q.objective_id}' isn't in its module")
        answers = q.answer if isinstance(q.answer, list) else [q.answer]
        if q.type in {"mcq", "multiSelect", "ordering"}:
            if not q.options or len(q.options) < 2:
                r.errors.append(f"{qw}: needs at least two options")
                continue
            if any(a not in q.options for a in answers):
                r.errors.append(f"{qw}: answer isn't among the options")
            if q.type == "mcq" and isinstance(q.answer, list):
                r.errors.append(f"{qw}: an mcq has exactly one answer")
            if q.type == "ordering" and sorted(answers) != sorted(q.options):
                r.errors.append(f"{qw}: an ordering answer must use every option once")
        elif isinstance(q.answer, list):
            r.errors.append(f"{qw}: {q.type} answers are a single text")
