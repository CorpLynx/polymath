"""Pipeline output schemas map onto the course package and report their own structural problems."""

from __future__ import annotations

from app.schemas.course_package import Card, CoursePackage, Lesson, Quiz, QuizQuestion, SourceRef
from app.schemas.intake import Brief
from app.schemas.pipeline import (
    GraphObjective,
    LessonContent,
    ObjectiveGraph,
    Outline,
    OutlineLesson,
    OutlineModule,
    RankedSource,
    RankedSources,
)

GRAPH = ObjectiveGraph(
    objectives=[
        GraphObjective(id="obj-a", text="Name the parts of an atom", bloom_level="remember", cluster="Atoms"),
        GraphObjective(
            id="obj-b",
            text="Calculate molar mass",
            bloom_level="apply",
            prereq_ids=["obj-a"],
            cluster="Moles",
        ),
    ]
)
BRIEF = Brief(
    topic="Chemistry", scope="Basics", goal="Pass", level="beginner", daily_minutes=20, formats=["read"]
)


def lesson(lesson_id: str, objective: str, source: str = "openstax:chemistry-2e") -> OutlineLesson:
    ref = SourceRef(source_id=source, locator="§1.1")
    return OutlineLesson(
        id=lesson_id,
        kind="read",
        title=lesson_id,
        summary="s",
        est_minutes=15,
        objective_ids=[objective],
        source_refs=[ref],
    )


OUTLINE = Outline(
    title="Chemistry basics",
    subject="Chemistry",
    symbol_name="flask",
    accent_hue=0.55,
    modules=[
        OutlineModule(
            id="m1", title="Atoms", summary="s", objective_ids=["obj-a"], lessons=[lesson("m1-l1", "obj-a")]
        ),
        OutlineModule(
            id="m2", title="Moles", summary="s", objective_ids=["obj-b"], lessons=[lesson("m2-l1", "obj-b")]
        ),
    ],
)


def test_outline_maps_onto_package_modules_and_course_info() -> None:
    modules = OUTLINE.to_modules(GRAPH)
    assert [(m.id, m.order, m.content_status) for m in modules] == [("m1", 1, "ready"), ("m2", 2, "pending")]
    first = modules[0].lessons[0]
    assert (first.id, first.kind, first.est_minutes, first.objective_ids) == ("m1-l1", "read", 15, ["obj-a"])
    assert first.source_refs[0].locator == "§1.1" and first.body_markdown is None
    assert modules[1].objectives[0].text == "Calculate molar mass"
    info = OUTLINE.to_course_info(BRIEF)
    assert (info.title, info.goal, info.daily_minutes, info.estimated_hours) == (
        "Chemistry basics",
        "Pass",
        20,
        0.5,
    )
    CoursePackage(course=info, modules=modules, sources=[])  # validates as a package


def test_lesson_content_fills_a_lesson() -> None:
    question = QuizQuestion(
        id="m1-l1-q1",
        type="mcq",
        prompt="?",
        options=["a", "b"],
        answer="a",
        explanation="e",
        objective_id="obj-a",
    )
    content = LessonContent(
        lesson_id="m1-l1",
        body_markdown="Objective: x\n\n## One",
        quiz=Quiz(id="m1-l1-quiz", kind="lesson", questions=[question]),
        cards=[Card(id="m1-l1-c1", type="basic", front="f", back="b")],
    )
    filled = content.apply_to(OUTLINE.modules[0].lessons[0].to_lesson())
    assert isinstance(filled, Lesson) and filled.id == "m1-l1" and filled.objective_ids == ["obj-a"]
    assert (
        filled.body_markdown and filled.quiz is not None and len(filled.cards) == 1 and filled.is_ai_written
    )


def test_structural_issues_are_reported() -> None:
    assert GRAPH.issues() == [] and OUTLINE.issues({"obj-a", "obj-b"}, {"openstax:chemistry-2e"}) == []
    cyclic = ObjectiveGraph(
        objectives=[
            GraphObjective(id="obj-a", text="t", bloom_level="apply", prereq_ids=["obj-b"], cluster="c"),
            GraphObjective(
                id="obj-b", text="t", bloom_level="apply", prereq_ids=["obj-a", "obj-x"], cluster="c"
            ),
            GraphObjective(id="obj-b", text="t", bloom_level="apply", cluster="c"),
        ]
    )
    problems = cyclic.issues()
    assert "objective id obj-b is used twice" in problems
    assert "obj-b: prerequisite obj-x isn't an objective" in problems
    assert any("cycle" in p for p in problems)
    bad = Outline.model_validate(
        {**OUTLINE.model_dump(), "modules": [OUTLINE.modules[0], OUTLINE.modules[0]]}
    )
    assert "id m1 is used twice" in bad.issues({"obj-a"}, set())
    assert "m1-l1: unknown source openstax:chemistry-2e" in bad.issues({"obj-a"}, set())
    ranked = RankedSources(
        sources=[
            RankedSource(candidate_id="a", score=0.9, role="core", reasons=["free"]),
            RankedSource(candidate_id="b", score=0.8, role="core", reasons=["good"]),
        ]
    )
    core = ranked.core()
    assert core is not None and core.candidate_id == "a"
    assert ranked.issues({"a"}) == ["b isn't one of the candidates", "more than one source has the role core"]
