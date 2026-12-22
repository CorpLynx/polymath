from __future__ import annotations

from app.lessonformat import validate_lesson
from tools.build_sample_course import FIXTURES, OUTPUT, RESOURCES, SAMPLES, build, render


def test_sample_course_has_no_errors_or_warnings() -> None:
    _, report = build()
    assert report.errors == []
    assert report.warnings == []


def test_committed_sample_course_is_up_to_date() -> None:
    package, _ = build()
    assert OUTPUT.read_text() == render(package), "run: uv run python -m tools.build_sample_course"


def test_sample_course_matches_the_spec_outline() -> None:
    package, _ = build()
    shape = [
        (m.title, [(lesson.kind, lesson.est_minutes) for lesson in m.lessons], m.content_status)
        for m in package.modules
    ]
    assert shape == [
        (
            "Atoms and the periodic table",
            [("read", 15), ("read", 20), ("watch", 15), ("practice", 15)],
            "ready",
        ),
        ("Bonds and molecules", [("read", 20), ("practice", 20), ("watch", 15)], "ready"),
        ("Reactions and amounts", [("read", 20), ("read", 20), ("practice", 25), ("project", 30)], "pending"),
    ]
    ready = [lesson for m in package.modules if m.content_status == "ready" for lesson in m.lessons]
    assert all(8 <= len(lesson.cards) <= 10 for lesson in ready)
    assert [m.gate_quiz.question_count if m.gate_quiz else None for m in package.modules] == [10, 10, None]
    assert [s.id for s in package.sources if s.is_core] == ["openstax-chem2e"]
    assert package.course.level == "beginner" and package.course.daily_minutes == 20


def test_sample_course_covers_the_renderer_paths() -> None:
    package, _ = build()
    bodies = "\n".join(lesson.body_markdown or "" for m in package.modules for lesson in m.lessons)
    for needed in (
        "```check",
        "```video",
        "kind: safety",
        "```exercise",
        "$$",
        "\\ce{",
        "[[cite:",
        "| --- |",
    ):
        assert needed in bodies, needed
    assert any(lesson.kind == "project" for m in package.modules for lesson in m.lessons)


def test_every_ready_lesson_is_long_enough_for_its_kind() -> None:
    package, _ = build()
    sources = {s.id for s in package.sources}
    for m in package.modules:
        objectives = {o.id for o in m.objectives}
        for lesson in m.lessons:
            if lesson.body_markdown:
                report = validate_lesson(
                    lesson.body_markdown,
                    source_ids=sources,
                    objective_ids=objectives,
                    lesson_kind=lesson.kind,
                )
                floor = 150 if lesson.kind == "watch" else 600
                assert report.word_count >= floor, (lesson.id, report.word_count)


def test_latin_sample_covers_the_language_archetype() -> None:
    package, report = build(FIXTURES / "beginner-latin")
    assert report.errors == [] and report.warnings == []
    assert (RESOURCES / SAMPLES["beginner-latin"]).read_text() == render(package)
    assert package.course.language == "la"
    assert [m.content_status for m in package.modules] == ["ready"]
    cards = [c for lesson in package.modules[0].lessons for c in lesson.cards]
    assert sum(c.type == "typed" for c in cards) >= 10
    assert any("reverse" in c.tags for c in cards), "vocabulary has reverse cards"
    bodies = "\n".join(lesson.body_markdown or "" for lesson in package.modules[0].lessons)
    assert "```gloss" in bodies and "Gallia est omnis" in bodies
    assert "```exercise" in bodies
