"""The stages' own rules, without running a build: archetypes, known objectives, source picking, outline
checks, id assignment, critic routing and the package's link, quote and safety rules."""

from __future__ import annotations

from typing import Any

import pytest

from app.package_check import PackageReport
from app.pipeline.stages.brief import classify, normalize
from app.pipeline.stages.critic import (
    CRITIC_SOURCE_FIELDS,
    CRITIC_SOURCE_LEFT_OUT,
    grouped_findings,
    target,
    to_rewrite,
)
from app.pipeline.stages.curriculum_map import drop_known, known
from app.pipeline.stages.outline import apply_patch, hours_warning, outline_problems
from app.pipeline.stages.package import finish, long_quotes, risky_word, scrub_links
from app.pipeline.stages.verify_rank import pick_core, slug, to_source
from app.pipeline.stages.write_module import (
    apply_lesson_patch,
    gate_size,
    renumber_gate,
    renumber_lesson,
    substance_changes,
)
from app.schemas.course_package import (
    Card,
    CourseInfo,
    CoursePackage,
    Lesson,
    Module,
    Objective,
    PlacementResult,
    Quiz,
    QuizQuestion,
    Source,
    SourceRef,
)
from app.schemas.intake import Brief, ObjectiveMastery, PreviousCourseSummary
from app.schemas.pipeline import (
    CriticIssue,
    GraphObjective,
    LessonContent,
    LessonPatch,
    ObjectiveGraph,
    ObjectiveWording,
    Outline,
    OutlineLesson,
    OutlineModule,
    OutlinePatch,
    RankedSource,
    Replacement,
    RevisionChange,
    RevisionOp,
    SourceLocator,
)
from app.sources.base import SectionLink, SourceCandidate


def brief(topic: str, **extra: object) -> Brief:
    values: dict[str, object] = {
        "topic": topic,
        "scope": "",
        "goal": "",
        "level": "beginner",
        "daily_minutes": 20,
        "formats": ["read"],
    }
    return Brief.model_validate({**values, **extra})


@pytest.mark.parametrize(
    ("topic", "archetype"),
    [
        ("Beginner Latin", "language"),
        ("The Python programming language", "technical"),
        ("Writing Poetry", "writing_craft"),
        ("Film photography", "visual_craft"),
        ("Quantum Cryptography", "technical"),
        ("Intro Chemistry", "conceptual_science"),
        ("The history of Rome", "conceptual_science"),
    ],
)
def test_the_archetype_comes_from_the_topic(topic: str, archetype: str) -> None:
    assert classify(brief(topic)) == archetype


def test_normalizing_collapses_spaces_and_duplicates() -> None:
    b = normalize(
        brief("  Intro   chemistry ", prior_knowledge=["Algebra", "algebra ", ""], formats=["read", "read"])
    )
    assert b.topic == "Intro chemistry" and b.prior_knowledge == ["Algebra"] and b.formats == ["read"]


def test_known_objectives_are_listed_and_dropped() -> None:
    b = brief(
        "Chemistry",
        placement=PlacementResult(score=0.6, known_objective_ids=["obj-a"]),
        previous_course=PreviousCourseSummary(
            title="Pre-chem",
            level="beginner",
            objectives=[
                ObjectiveMastery(objective_id="p1", text="Use units", mastery=0.9),
                ObjectiveMastery(objective_id="p2", text="Read graphs", mastery=0.5),
            ],
        ),
    )
    assert known(b) == {
        "placementKnownObjectiveIds": ["obj-a"],
        "priorKnowledge": [],
        "previousCourseMastered": ["Use units"],
    }
    graph = ObjectiveGraph(
        objectives=[
            GraphObjective(id="obj-a", text="Name atoms", bloom_level="remember", cluster="c"),
            GraphObjective(
                id="obj-b", text="Count atoms", bloom_level="apply", cluster="c", prereq_ids=["obj-a"]
            ),
        ]
    )
    kept = drop_known(graph, {"obj-a"})
    assert [o.id for o in kept.objectives] == ["obj-b"] and kept.objectives[0].prereq_ids == []
    assert drop_known(graph, {"other"}) is graph


def candidate(cid: str, kind: str = "textbook", access: str = "freeFullText") -> SourceCandidate:
    return SourceCandidate.model_validate(
        {
            "id": cid,
            "adapter": "t",
            "provider": "web",
            "kind": kind,
            "title": cid,
            "url": f"https://x.org/{cid}",
            "access": access,
        }
    )


def ranked(cid: str, role: str = "supporting") -> RankedSource:
    return RankedSource.model_validate({"candidate_id": cid, "score": 0.5, "role": role, "reasons": ["r"]})


def test_the_core_text_is_a_free_book_unless_the_ranker_chose_one() -> None:
    video, paid, free = candidate("v", "video"), candidate("p", access="buy"), candidate("f")
    assert pick_core([(video, ranked("v", "core")), (paid, ranked("p")), (free, ranked("f"))]) == 2
    assert pick_core([(paid, ranked("p", "core")), (free, ranked("f"))]) == 0
    assert pick_core([(video, ranked("v")), (candidate("a", "article"), ranked("a"))]) == 1


def test_source_ids_are_unique_slugs_and_sections_merge() -> None:
    taken: set[str] = set()
    assert [slug("OpenStax:Chemistry 2e", taken) for _ in range(3)] == [
        "openstax-chemistry-2e",
        "openstax-chemistry-2e-2",
        "openstax-chemistry-2e-3",
    ]
    c = candidate("c").model_copy(
        update={"sections": [SectionLink(locator="§1", url="https://x.org/1"), SectionLink(locator="§2")]}
    )
    r = ranked("c").model_copy(
        update={
            "locators": [SourceLocator(locator="§2"), SourceLocator(locator="§3")],
            "reasons": ["a", "b", "c"],
        }
    )
    source = to_source(c, r, "src")
    assert source.sections == ["§1", "§2", "§3"] and source.section_urls == {"§1": "https://x.org/1"}
    assert source.ai_summary == "a; b"


def outline_of(*modules: OutlineModule) -> Outline:
    return Outline(title="T", subject="S", symbol_name="flask", accent_hue=0.5, modules=list(modules))


def module(mid: str, objectives: list[str], *, capstone: bool = False, minutes: int = 15) -> OutlineModule:
    lessons = [
        OutlineLesson(
            id=f"{mid}-l{i}",
            kind="read",
            title="L",
            summary="S",
            est_minutes=minutes,
            objective_ids=[o],
            source_refs=[SourceRef(source_id="src")],
        )
        for i, o in enumerate(objectives, start=1)
    ]
    return OutlineModule(
        id=mid, title=mid, summary="S", objective_ids=objectives, lessons=lessons, is_capstone=capstone
    )


GRAPH = ObjectiveGraph(
    objectives=[
        GraphObjective(
            id=f"o{i}", text="Do", bloom_level="apply", cluster="c", prereq_ids=[f"o{i - 1}"] if i > 1 else []
        )
        for i in range(1, 5)
    ]
)


def test_a_good_outline_has_no_problems_and_each_rule_is_checked() -> None:
    check = outline_problems(GRAPH, {"src"})
    good = outline_of(
        module("m1", ["o1"]), module("m2", ["o2"]), module("m3", ["o3"]), module("m4", ["o4"], capstone=True)
    )
    assert check(good) == []
    swapped = outline_of(
        module("m1", ["o2"]), module("m2", ["o1"]), module("m3", ["o3"]), module("m4", ["o4"], capstone=True)
    )
    assert "o2 is taught before its prerequisite o1" in check(swapped)
    short = outline_of(module("m1", ["o1", "o2", "o3"]), module("m2", ["o4"], minutes=35, capstone=True))
    problems = check(short)
    assert any("write 4 to 12 modules" in p for p in problems)
    assert any("m2-l1: estMinutes" in p for p in problems)
    no_capstone = outline_of(
        module("m1", ["o1"]), module("m2", ["o2"]), module("m3", ["o3"]), module("m4", ["o4"])
    )
    assert "the last module must be a capstone with isCapstone true" in check(no_capstone)
    missing = outline_of(
        module("m1", ["o1"]), module("m2", ["o2"]), module("m3", ["o3"]), module("m4", ["o9"], capstone=True)
    )
    problems = check(missing)
    assert "objective o4 isn't in any module" in problems and any(
        "unknown objective o9" in p for p in problems
    )


def test_hours_warning_only_when_the_lessons_need_more_time() -> None:
    o = outline_of(module("m1", ["o1", "o2"]), module("m2", ["o3", "o4"], capstone=True))
    assert hours_warning(o, None) is None and hours_warning(o, 80) is None  # 60 lesson + 20 gate minutes
    warning = hours_warning(o, 60)
    assert warning is not None and "need about 1.3 hours, more than the 1 hour you have" in warning


def test_the_server_assigns_quiz_card_and_gate_ids() -> None:
    question = QuizQuestion(
        id="x", type="mcq", prompt="P", options=["a", "b"], answer="a", explanation="E", objective_id="o1"
    )
    content = LessonContent(
        lesson_id="wrong",
        body_markdown="B",
        quiz=Quiz(id="quiz", kind="gate", question_count=3, questions=[question, question]),
        cards=[Card(id="c", type="basic", front="F", back="B")] * 2,
    )
    renamed = renumber_lesson(content, "m1-l2")
    assert renamed.lesson_id == "m1-l2" and renamed.quiz.id == "m1-l2-quiz" and renamed.quiz.kind == "lesson"
    assert [q.id for q in renamed.quiz.questions] == [
        "m1-l2-q1",
        "m1-l2-q2",
    ] and renamed.quiz.question_count is None
    assert [c.id for c in renamed.cards] == ["m1-l2-c1", "m1-l2-c2"]
    gate = renumber_gate(Quiz(id="g", kind="lesson", questions=[question] * 3), "m1", 8)
    assert gate.id == "m1-gate" and gate.kind == "gate" and gate.question_count == 8
    assert [q.id for q in gate.questions] == ["m1-g1", "m1-g2", "m1-g3"]
    assert [gate_size(n) for n in (1, 4, 6, 9)] == [8, 8, 12, 15]


def test_critic_issues_go_to_the_lesson_the_gate_or_the_outline() -> None:
    o = outline_of(module("m1", ["o1", "o2"]), module("m2", ["o3"], capstone=True))

    def issue(item: str) -> CriticIssue:
        return CriticIssue(item_id=item, severity="major", kind="quiz", problem="p", fix="f")

    assert [target(issue(i), o) for i in ("m1-l2-q3", "m1-l1", "m1-gate", "m1-g4", "m2-l1", "o3")] == [
        "m1-l2",
        "m1-l1",
        "gate",
        "gate",
        "outline",
        "outline",
    ]


def test_links_to_denied_sites_are_removed_from_lessons() -> None:
    text, removed = scrub_links(
        "See [the book](https://libgen.is/book/123), [OpenStax](https://openstax.org/books/x) "
        "and https://annas-archive.org/md5/abc for more."
    )
    assert removed == 2
    assert text == "See the book, [OpenStax](https://openstax.org/books/x) and (link removed) for more."


def test_long_quotes_are_counted_outside_fenced_blocks() -> None:
    long = " ".join(["word"] * 60)
    assert long_quotes(f"> {long}\n\nText.") == 1
    assert long_quotes(f'He wrote "{long}" once.') == 1
    assert long_quotes('> A short quote.\n\nShe said "a few words".') == 0
    fenced = '```check\nprompt: "' + " ".join(["a"] * 30) + '"\nanswer: "' + " ".join(["b"] * 30) + '"\n```\n'
    assert long_quotes(fenced) == 0


def lesson(kind: str, body: str) -> Lesson:
    return Lesson(
        id="l1",
        kind=kind,
        title="Mixing paints",
        est_minutes=15,
        objective_ids=["o1"],
        body_markdown=body,
        source_refs=[SourceRef(source_id="s1", locator="ch. 1"), SourceRef(source_id="gone", locator="")],
    )


def test_hands_on_lessons_with_risky_materials_need_a_safety_note() -> None:
    assert risky_word(lesson("project", "Thin the paint with a solvent.")) == "solvent"
    assert risky_word(lesson("read", "Thin the paint with a solvent.")) is None
    safe = "Thin it.\n```callout\nkind: safety\ntext: Ventilate the room.\n```\nUse a solvent."
    assert risky_word(lesson("project", safe)) is None


def test_finishing_drops_denied_sources_and_flags_problems() -> None:
    pkg = CoursePackage(
        course=CourseInfo(
            title="T",
            subject="S",
            goal="G",
            level="beginner",
            daily_minutes=20,
            estimated_hours=1,
            symbol_name="book",
            accent_hue=0.5,
        ),
        modules=[
            Module(
                id="m1",
                order=1,
                title="M",
                summary="S",
                objectives=[Objective(id="o1", text="Do", bloom_level="apply")],
                lessons=[lesson("project", "Use a solvent. See https://z-library.sk/book/1.")],
                content_status="ready",
            )
        ],
        sources=[
            Source(
                id="s1",
                kind="textbook",
                title="Book",
                url="https://openstax.org/books/x",
                provider="openstax",
                access="freeFullText",
                license="CC BY 4.0",
                section_urls={"ch. 1": "https://openstax.org/books/x/1", "ch. 2": "https://libgen.is/x"},
            ),
            Source(
                id="gone",
                kind="book",
                title="Pirated",
                url="https://annas-archive.org/md5/1",
                provider="web",
                access="buy",
            ),
        ],
    )
    cleaned, warnings = finish(pkg)
    assert [s.id for s in cleaned.sources] == ["s1"]
    assert cleaned.sources[0].section_urls == {"ch. 1": "https://openstax.org/books/x/1"}
    first = cleaned.modules[0].lessons[0]
    assert [r.source_id for r in first.source_refs] == ["s1"] and "z-library" not in (
        first.body_markdown or ""
    )
    assert "“Mixing paints” mentions solvents but has no safety note." in warnings
    assert "Removed 1 links to sites that aren't allowed." in warnings
    assert cleaned.build_report.warnings == warnings


def test_style_issues_in_titles_and_objectives_go_to_the_outline_and_the_rest_to_the_lesson() -> None:
    o = outline_of(module("m1", ["o1", "o2"]), module("m2", ["o3"], capstone=True))

    def style(item: str, part: str) -> CriticIssue:
        return CriticIssue.model_validate(
            {"item_id": item, "severity": "major", "kind": "style", "part": part, "problem": "p", "fix": "f"}
        )

    assert target(style("m1-l1", "title"), o) == "outline"
    assert target(style("o1", "objective"), o) == "outline"
    assert target(style("m1-l1", "heading"), o) == "m1-l1"
    assert target(style("m1-l2-c3", "card"), o) == "m1-l2"


def test_after_an_outline_revision_only_changed_lessons_are_rewritten() -> None:
    before = outline_of(module("m1", ["o1", "o2"]), module("m2", ["o3"], capstone=True))
    retitled = before.model_copy(deep=True)
    retitled.modules[0].lessons[0].title = "A plainer title"
    assert to_rewrite(before, retitled, set()) == set()
    assert to_rewrite(before, retitled, {"m1-l2"}) == {"m1-l2"}
    reworded = retitled.model_copy(update={"reworded_objectives": [ObjectiveWording(id="o2", text="Do it")]})
    assert to_rewrite(before, reworded, set()) == {"m1-l2", "gate"}
    resummarized = before.model_copy(deep=True)
    resummarized.modules[0].lessons[0].summary = "Now covers more"
    assert to_rewrite(before, resummarized, set()) == {"m1-l1"}


def test_reworded_objectives_replace_the_graphs_text() -> None:
    o = outline_of(module("m1", ["o1"])).model_copy(
        update={"reworded_objectives": [ObjectiveWording(id="o1", text="Balance a combustion reaction")]}
    )
    assert [x.text for x in o.reword(GRAPH).objectives][:2] == ["Balance a combustion reaction", "Do"]
    assert outline_of(module("m1", ["o1"])).reword(GRAPH) is GRAPH


def draft(body: str, answer: str = "a") -> LessonContent:
    question = QuizQuestion(
        id="q", type="mcq", prompt="P", options=["a", "b"], answer=answer, explanation="E", objective_id="o1"
    )
    return LessonContent(
        lesson_id="l", body_markdown=body, quiz=Quiz(id="q", kind="lesson", questions=[question]), cards=[]
    )


BODY = """Objective: count atoms.

## Counting atoms

Each atom counts once [[cite:chem @ ch. 4]].

```python
print(2 + 2)
```

```check
type: mcq
prompt: "Which?"
options: ["a", "b"]
answer: "a"
explanation: "Because."
objective: o1
```
"""


def test_a_wording_only_rewrite_must_keep_citations_code_and_answers() -> None:
    reworded = BODY.replace("Each atom counts once", "Every atom is counted one time")
    assert substance_changes(draft(BODY), draft(reworded)) == []
    assert substance_changes(draft(BODY), draft(BODY.replace("ch. 4", "ch. 5"))) == ["citations"]
    assert substance_changes(draft(BODY), draft(BODY.replace("2 + 2", "2 + 3"))) == ["code blocks"]
    assert substance_changes(draft(BODY), draft(BODY.replace('answer: "a"', 'answer: "b"'))) == [
        "check answers"
    ]
    assert substance_changes(draft(BODY), draft(BODY, answer="b")) == ["quiz answers"]


def test_watch_lessons_need_a_video_source_when_videos_are_known() -> None:
    o = outline_of(
        module("m1", ["o1"]), module("m2", ["o2"]), module("m3", ["o3"]), module("m4", ["o4"], capstone=True)
    )
    o.modules[0].lessons[0].kind = "watch"
    assert outline_problems(GRAPH, {"src"})(o) == []  # no video information: not checked
    assert (
        "m1-l1: a watch lesson must reference one of the video sources; there are none, so give it another kind"
        in (outline_problems(GRAPH, {"src"}, set())(o))
    )
    o.modules[0].lessons[0].source_refs.append(SourceRef(source_id="vid"))
    assert outline_problems(GRAPH, {"src", "vid"}, {"vid"})(o) == []


def four_modules() -> Outline:
    return outline_of(
        module("m1", ["o1"]), module("m2", ["o2"]), module("m3", ["o3"]), module("m4", ["o4"], capstone=True)
    )


def op(
    name: Any, target: str, parent: str | None = None, after: str | None = None, **change: Any
) -> RevisionOp:
    return RevisionOp(
        op=name,
        target_id=target,
        parent_id=parent,
        after_id=after,
        change=RevisionChange(**change) if change else None,
        reason="r",
    )


def patched(outline: Outline, *ops: RevisionOp, **extra: Any) -> Outline:
    result, problems = apply_patch(outline, OutlinePatch(ops=list(ops), **extra))
    assert problems == [] and result is not None
    return result


def test_a_patch_changes_only_the_items_it_names() -> None:
    before = four_modules()
    after = patched(before, op("update_lesson", "m3-l1", summary="Covers ratios first"))
    assert after.modules[2].lessons[0].summary == "Covers ratios first"
    assert after.modules[2].lessons[0].title == "L"  # fields left null keep their value
    for old, new in zip(before.modules, after.modules, strict=True):
        if old.id != "m3":
            assert old.model_dump() == new.model_dump()
    assert to_rewrite(before, after, set()) == set()  # module 1 isn't touched, so nothing is rewritten
    after = patched(before, op("update_lesson", "m1-l1", est_minutes=20))
    assert to_rewrite(before, after, set()) == {"m1-l1"}


def test_patches_add_move_and_remove_lessons_and_modules() -> None:
    new_lesson: dict[str, Any] = {
        "title": "Ratios",
        "summary": "S",
        "kind": "practice",
        "est_minutes": 15,
        "objective_ids": ["o2"],
        "source_refs": [SourceRef(source_id="src")],
    }
    after = patched(
        four_modules(),
        op("add_lesson", "m2-l2", parent="m2", after="m2-l1", **new_lesson),
        op("move_lesson", "m2-l2", parent="m3", after=None),
        op("add_module", "m5", after="m3", title="Extra", summary="S", objective_ids=["o3"]),
        op("add_lesson", "m5-l1", parent="m5", **{**new_lesson, "objective_ids": ["o3"]}),
        op("remove_lesson", "m1-l1"),
        op("add_lesson", "m1-l9", parent="m1", **{**new_lesson, "objective_ids": ["o1"]}),
        title="A plainer course title",
        reworded_objectives=[ObjectiveWording(id="o1", text="Do it")],
    )
    assert [m.id for m in after.modules] == ["m1", "m2", "m3", "m5", "m4"]
    assert [les.id for les in after.modules[2].lessons] == ["m2-l2", "m3-l1"]
    assert [les.id for les in after.modules[0].lessons] == ["m1-l9"]
    assert after.title == "A plainer course title" and after.reworded_objectives[0].text == "Do it"
    after = patched(four_modules(), op("remove_module", "m3"))
    assert [m.id for m in after.modules] == ["m1", "m2", "m4"]


def test_bad_patches_are_refused_with_the_problems_for_the_repair_call() -> None:
    def problems(*ops: RevisionOp) -> list[str]:
        result, found = apply_patch(four_modules(), OutlinePatch(ops=list(ops)))
        assert result is None
        return found

    assert problems(op("update_lesson", "m9-l1", title="x")) == [
        "op 1 (update_lesson m9-l1): there is no lesson m9-l1"
    ]
    assert problems(op("remove_module", "m4")) == [
        "op 1 (remove_module m4): the capstone module can't be removed"
    ]
    assert problems(op("add_module", "m9", after="m4", title="t", summary="s", objective_ids=["o1"])) == [
        "op 1 (add_module m9): new modules go before the capstone"
    ]
    assert problems(op("add_lesson", "m1-l1", parent="m1", title="t")) == [
        "op 1 (add_lesson m1-l1): the id m1-l1 is already used"
    ]
    assert problems(op("add_lesson", "m1-l5", parent="m1", title="t")) == [
        "op 1 (add_lesson m1-l5): a new lesson needs estMinutes, kind, objectiveIds, sourceRefs, summary"
    ]
    assert problems(op("update_module", "m1", est_minutes=10)) == [
        "op 1 (update_module m1): a module has no estMinutes"
    ]
    assert problems(op("update_lesson", "m1-l1", est_minutes=90))[0].startswith(
        "op 1 (update_lesson m1-l1): "
    )
    # A new module with no lessons fails when the whole outline is validated.
    empty = op("add_module", "m9", after="m1", title="t", summary="s", objective_ids=["o1"])
    assert any("lessons" in p for p in problems(empty))


def test_every_source_field_is_either_sent_to_the_critic_or_left_out_on_purpose() -> None:
    assert set(CRITIC_SOURCE_FIELDS).isdisjoint(CRITIC_SOURCE_LEFT_OUT)
    assert set(CRITIC_SOURCE_FIELDS) | set(CRITIC_SOURCE_LEFT_OUT) == set(Source.model_fields)


def test_validator_findings_are_grouped_by_item_and_listed_once() -> None:
    report = PackageReport(
        errors=["lesson 'm1-l2': ready modules need a lesson body"],
        warnings=[
            "lesson 'm1-l2': has 4 cards; the target is 5-12",
            "lesson 'm1-l2': has 4 cards; the target is 5-12",
            "lesson 'm1-l3': has no end-of-lesson quiz",
            "a course should have exactly one core text, found 2",
        ],
    )
    assert grouped_findings(report) == {
        "errors": {"lesson 'm1-l2'": ["ready modules need a lesson body"]},
        "warnings": {
            "lesson 'm1-l2'": ["has 4 cards; the target is 5-12"],
            "lesson 'm1-l3'": ["has no end-of-lesson quiz"],
            "course": ["a course should have exactly one core text, found 2"],
        },
    }


def patched_lesson(
    content: LessonContent, *edits: tuple[str, str, str, str]
) -> tuple[LessonContent, list[str]]:
    patch = LessonPatch(
        replacements=[Replacement(target=t, field=f, quote=q, replacement=r) for t, f, q, r in edits]
    )
    return apply_lesson_patch(content, patch)


def test_a_lesson_patch_replaces_exact_text_in_the_body_quiz_and_cards() -> None:
    before = draft(BODY).model_copy(
        update={"cards": [Card(id="l-c1", type="basic", front="Atoms count", back="once")]}
    )
    after, problems = patched_lesson(
        before,
        ("body", "body", "Each atom counts once", "Each atom is counted once"),
        ("q", "prompt", "P", "Which one?"),
        ("q", "options", "b", "c"),
        ("q", "explanation", "E", "Because a is right."),
        ("l-c1", "back", "once", "exactly once"),
    )
    assert problems == []
    assert "Each atom is counted once [[cite:chem @ ch. 4]]." in after.body_markdown
    question = after.quiz.questions[0]
    assert (question.prompt, question.options, question.explanation) == (
        "Which one?",
        ["a", "c"],
        "Because a is right.",
    )
    assert after.cards[0].back == "exactly once" and before.cards[0].back == "once"  # the draft is untouched
    assert patched_lesson(before, ("q", "answer", "a", "b"))[0].quiz.questions[0].answer == "b"


def test_bad_lesson_patches_are_refused_with_the_problems_for_the_repair_call() -> None:
    before = draft(BODY)
    assert patched_lesson(before, ("body", "body", "not in the lesson", "x"))[1] == [
        "body: the quote isn't in it; copy it exactly, with enough words to be unique"
    ]
    # "bjective" is in "Objective: count atoms." and in the check block's "objective: o1".
    assert "appears 2 times" in patched_lesson(before, ("body", "body", "bjective", "x"))[1][0]
    assert patched_lesson(before, ("q9", "prompt", "P", "x"))[1] == [
        "q9: there is no question or card with this id; use body for the lesson body"
    ]
    assert patched_lesson(before, ("q", "front", "P", "x"))[1] == ["q front: a question has no field front"]
    assert patched_lesson(before, ("q", "options", "z", "x"))[1] == [
        "q options: quote one option's whole text exactly"
    ]
    broken = patched_lesson(before, ("body", "body", "```python\nprint(2 + 2)\n```", "print(2 + 2)"))[1]
    assert broken == ["the replacements add, remove or break a fenced block; keep every block's fences"]
