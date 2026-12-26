"""Model outputs of the course-builder pipeline (docs/spec/13-prompt-contracts.md, "Calls").

They map onto the course package: `GraphObjective` becomes an `Objective`, `OutlineModule` and `OutlineLesson`
become a `Module` and `Lesson` (stable ids, kinds, estMinutes, objectiveIds, sourceRefs), and `LessonContent`
fills in a lesson's body, quiz, cards and rubric. The shapes follow the structured-output rules in
`app.providers.schema`: no maps, no recursion, few nullable fields.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.schemas.base import APIModel
from app.schemas.course_package import (
    BloomLevel,
    Card,
    ContentStatus,
    CourseInfo,
    Lesson,
    LessonKind,
    Module,
    Objective,
    Quiz,
    RubricCriterion,
    SourceRef,
)
from app.schemas.intake import Brief

# --- curriculum_map -----------------------------------------------------------------------------------------


class GraphObjective(APIModel):
    id: str = Field(min_length=1)  # stable, kebab-case: "obj-balance-equations"
    text: str = Field(min_length=1)  # one measurable outcome that starts with a verb
    bloom_level: BloomLevel
    prereq_ids: list[str] = []
    cluster: str  # the module-sized group it belongs to, e.g. "Atoms and the periodic table"
    search_terms: list[str] = []  # for source discovery

    def to_objective(self) -> Objective:
        return Objective(id=self.id, text=self.text, bloom_level=self.bloom_level)


class ObjectiveGraph(APIModel):
    objectives: list[GraphObjective] = Field(min_length=1)

    def by_id(self) -> dict[str, GraphObjective]:
        return {o.id: o for o in self.objectives}

    def clusters(self) -> dict[str, list[GraphObjective]]:
        """Objectives grouped by cluster, in first-seen order."""
        groups: dict[str, list[GraphObjective]] = {}
        for objective in self.objectives:
            groups.setdefault(objective.cluster, []).append(objective)
        return groups

    def issues(self) -> list[str]:
        """Structural problems: duplicate ids, unknown or circular prerequisites."""
        problems: list[str] = []
        seen: set[str] = set()
        for o in self.objectives:
            if o.id in seen:
                problems.append(f"objective id {o.id} is used twice")
            seen.add(o.id)
        for o in self.objectives:
            problems += [
                f"{o.id}: prerequisite {p} isn't an objective" for p in o.prereq_ids if p not in seen
            ]
        graph: dict[str, list[str]] = {}
        for o in self.objectives:
            graph.setdefault(o.id, []).extend(p for p in o.prereq_ids if p in seen)
        state: dict[str, int] = {}  # 1 visiting, 2 done

        def visit(node: str) -> bool:
            state[node] = 1
            for prereq in graph.get(node, []):
                if state.get(prereq) == 1 or (prereq not in state and visit(prereq)):
                    return True
            state[node] = 2
            return False

        for node in graph:
            if node not in state and visit(node):
                problems.append(f"prerequisites form a cycle through {node}")
                break
        return problems


# --- source_rank --------------------------------------------------------------------------------------------

SourceRole = Literal["core", "supporting", "video", "reference", "reject"]


class SourceLocator(APIModel):
    locator: str  # as used in sourceRefs and citations: "§2.3", "ch. 4", "12:30-18:05"
    objective_ids: list[str] = []  # the objectives this part covers


class RankedSource(APIModel):
    candidate_id: str
    score: float = Field(ge=0, le=1)
    role: SourceRole
    reasons: list[str] = Field(min_length=1)
    locators: list[SourceLocator] = []
    uncertain: bool = False  # something couldn't be judged (edition, level fit); the reasons say what


class RankedSources(APIModel):
    sources: list[RankedSource]

    def core(self) -> RankedSource | None:
        return next((s for s in self.sources if s.role == "core"), None)

    def issues(self, candidate_ids: set[str]) -> list[str]:
        problems = [
            f"{s.candidate_id} isn't one of the candidates"
            for s in self.sources
            if s.candidate_id not in candidate_ids
        ]
        if sum(1 for s in self.sources if s.role == "core") > 1:
            problems.append("more than one source has the role core")
        return problems


# --- outline ------------------------------------------------------------------------------------------------


class OutlineLesson(APIModel):
    id: str = Field(min_length=1)  # stable: "m1-l1"
    kind: LessonKind
    title: str
    summary: str  # what the lesson covers, for the writer
    est_minutes: int = Field(ge=5, le=40)  # the prompt asks for 10-25
    objective_ids: list[str] = Field(min_length=1)
    source_refs: list[SourceRef] = Field(min_length=1)

    def to_lesson(self) -> Lesson:
        return Lesson(
            id=self.id,
            kind=self.kind,
            title=self.title,
            est_minutes=self.est_minutes,
            objective_ids=list(self.objective_ids),
            source_refs=list(self.source_refs),
        )


class OutlineModule(APIModel):
    id: str = Field(min_length=1)  # stable: "m1"
    title: str
    summary: str
    objective_ids: list[str] = Field(min_length=1)
    lessons: list[OutlineLesson] = Field(min_length=1)
    is_capstone: bool = False

    def to_module(
        self, order: int, graph: ObjectiveGraph, content_status: ContentStatus = "pending"
    ) -> Module:
        objectives = graph.by_id()
        return Module(
            id=self.id,
            order=order,
            title=self.title,
            summary=self.summary,
            objectives=[objectives[i].to_objective() for i in self.objective_ids if i in objectives],
            lessons=[lesson.to_lesson() for lesson in self.lessons],
            content_status=content_status,
        )


class ObjectiveWording(APIModel):
    """A clearer wording for an objective from the curriculum map (same id, new text)."""

    id: str
    text: str


class Outline(APIModel):
    title: str  # course title
    subject: str
    symbol_name: str  # an SF Symbol name, e.g. "flask"
    accent_hue: float = Field(ge=0, le=1)
    modules: list[OutlineModule] = Field(min_length=1)
    hours_warning: str | None = None  # set when the lessons need more time than the target date allows
    # Set when reviewer notes flag an objective's wording; the package uses these texts instead.
    reworded_objectives: list[ObjectiveWording] = []

    def reword(self, graph: ObjectiveGraph) -> ObjectiveGraph:
        """The objective graph with this outline's rewordings applied."""
        texts = {w.id: w.text for w in self.reworded_objectives if w.text.strip()}
        if not texts:
            return graph
        return ObjectiveGraph(
            objectives=[o.model_copy(update={"text": texts.get(o.id, o.text)}) for o in graph.objectives]
        )

    def lesson_minutes(self) -> int:
        return sum(lesson.est_minutes for module in self.modules for lesson in module.lessons)

    def to_course_info(self, brief: Brief, estimated_hours: float | None = None) -> CourseInfo:
        """Course info from the outline and brief. Hours default to lesson time; add gates as needed."""
        hours = estimated_hours if estimated_hours is not None else round(self.lesson_minutes() / 60, 1)
        return CourseInfo(
            title=self.title,
            subject=self.subject,
            goal=brief.goal,
            level=brief.level,
            daily_minutes=brief.daily_minutes,
            estimated_hours=max(hours, 0.1),
            symbol_name=self.symbol_name,
            accent_hue=self.accent_hue,
            language=brief.language,
        )

    def to_modules(self, graph: ObjectiveGraph) -> list[Module]:
        """Package modules: the first is marked ready for module 1's content, the rest pending."""
        return [
            module.to_module(i, graph, "ready" if i == 1 else "pending")
            for i, module in enumerate(self.modules, start=1)
        ]

    def issues(self, objective_ids: set[str], source_ids: set[str]) -> list[str]:
        """Structural problems: duplicate ids, unknown objectives or sources."""
        problems: list[str] = []
        seen: set[str] = set()
        for module in self.modules:
            for item_id in [module.id, *(lesson.id for lesson in module.lessons)]:
                if item_id in seen:
                    problems.append(f"id {item_id} is used twice")
                seen.add(item_id)
            problems += [
                f"{module.id}: unknown objective {o}" for o in module.objective_ids if o not in objective_ids
            ]
            for lesson in module.lessons:
                problems += [
                    f"{lesson.id}: unknown objective {o}"
                    for o in lesson.objective_ids
                    if o not in objective_ids
                ]
                problems += [
                    f"{lesson.id}: unknown source {ref.source_id}"
                    for ref in lesson.source_refs
                    if ref.source_id not in source_ids
                ]
        return problems


# --- lesson_writer ------------------------------------------------------------------------------------------


class LessonContent(APIModel):
    lesson_id: str
    body_markdown: str
    quiz: Quiz  # kind "lesson": 3-5 questions on this lesson's objectives
    cards: list[Card]  # 5-12, following the card generation rules
    rubric: list[RubricCriterion] | None = None  # critique lessons only: 3-5 criteria scored 1-4

    def apply_to(self, lesson: Lesson) -> Lesson:
        """The outline's lesson with this content filled in."""
        return lesson.model_copy(
            update={
                "body_markdown": self.body_markdown,
                "quiz": self.quiz,
                "cards": list(self.cards),
                "rubric": self.rubric,
                "is_ai_written": True,
            }
        )


# --- critic -------------------------------------------------------------------------------------------------

Severity = Literal["blocker", "major", "minor"]
IssueKind = Literal[
    "coverage",
    "prerequisites",
    "grounding",
    "level",
    "timing",
    "quiz",
    "copyright",
    "safety",
    "format",
    "style",
    "accuracy",  # from the fact check: a wrong answer key, solution, calculation, count or claim
    "other",
]
# Which part of the item the issue is about. Style issues in titles and objectives go back to the outline.
IssuePart = Literal["title", "objective", "heading", "body", "caption", "card", "quiz", "other"]


class CriticIssue(APIModel):
    item_id: str  # the objective, module, lesson, question or card the issue is about
    severity: Severity
    kind: IssueKind
    part: IssuePart = "other"
    problem: str
    fix: str  # what to change, specifically; the critic never rewrites content itself


class CriticReport(APIModel):
    issues: list[CriticIssue] = []
    summary: str = ""

    def blocking(self) -> list[CriticIssue]:
        """Issues worth another writing round (blockers and major ones)."""
        return [issue for issue in self.issues if issue.severity != "minor"]


PatchField = Literal["body", "prompt", "options", "answer", "explanation", "front", "back"]


class Replacement(APIModel):
    """One exact edit: `quote` appears once in the field of the target, and becomes `replacement`."""

    target: str  # "body", or the id of a quiz question or card
    field: (
        PatchField  # body for the body; prompt, options, answer or explanation for a question; front or back
    )
    quote: str
    replacement: str


class LessonPatch(APIModel):
    """A fix to a written lesson that changes only the passages reviewer notes are about (lesson_patch)."""

    replacements: list[Replacement] = Field(min_length=1)


class FactIssue(APIModel):
    """One mistake the fact check found in a lesson or the gate pool."""

    item_id: str  # the lesson, question or card id
    severity: Severity
    part: IssuePart
    quote: str  # the exact words that are wrong, as printed in the item
    problem: str  # what is wrong and why
    correction: str  # the corrected text or value


class FactCheckReport(APIModel):
    issues: list[FactIssue] = []


class CriticFollowUpReport(CriticReport):
    """A follow-up review (critic_followup): also the refs ("p1", "p2", ...) of earlier issues now fixed."""

    resolved: list[str] = []


# --- revise -------------------------------------------------------------------------------------------------

RevisionOpName = Literal[
    "add_module",
    "update_module",
    "remove_module",
    "add_lesson",
    "update_lesson",
    "remove_lesson",
    "move_lesson",
]


class RevisionChange(APIModel):
    """New values for an added or updated item; null leaves a field as it is."""

    title: str | None = None
    summary: str | None = None
    kind: LessonKind | None = None
    est_minutes: int | None = None
    objective_ids: list[str] | None = None
    source_refs: list[SourceRef] | None = None


class RevisionOp(APIModel):
    op: RevisionOpName
    target_id: str  # the module or lesson; for adds, the new item's id
    parent_id: str | None = None  # the module, for add_lesson and move_lesson
    after_id: str | None = None  # place after this sibling; null puts it first
    change: RevisionChange | None = None
    reason: str


class RevisionPatch(APIModel):
    ops: list[RevisionOp]
    change_summary: list[str]  # every change in plain words, for the app's "What changed"


# --- outline_revision ---------------------------------------------------------------------------------------


class OutlinePatch(APIModel):
    """The critic loop's change to an outline: only what the reviewer's notes need, in the revise prompt's op
    format, applied by the server (`apply_patch` in the outline stage). Items it doesn't name stay as they
    were, so their lessons aren't written again."""

    ops: list[RevisionOp]
    reworded_objectives: list[ObjectiveWording] = []  # merged over the outline's earlier rewordings
    title: str | None = None  # a new course title, or null to keep it
