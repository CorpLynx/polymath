"""Builds the golden briefs, checks each package, saves the results and compares them with the previous run.

Builds run in this process with the same stages as the worker, without a database or queue. With
`--no-network` they use the FakeProvider and the fixed sources (the CI smoke run); otherwise the configured
provider, the real source adapters and live link checks.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from app.config import Settings
from app.costs import load_prices, summarize
from app.eval.checks import CheckResult, run_checks
from app.eval.golden import Golden
from app.pipeline import prompts
from app.pipeline.build import CACHE_WARMUP_SECONDS, STAGES
from app.pipeline.context import BuildContext, RecordingProvider
from app.pipeline.runner import MemoryStageStore, run_stages
from app.providers.base import LLMProvider
from app.providers.structured import complete_structured
from app.providers.usage import MeteredProvider, UsageMeter
from app.schemas.course_package import CoursePackage, Lesson
from app.schemas.evaluation import EvalRubric
from app.schemas.jobs import STAGES as STAGE_ORDER
from app.schemas.jobs import StageName
from app.sources.base import SourceAdapter
from app.sources.cache import MemoryCache

RESULTS_DIR = Path(__file__).resolve().parents[2] / "eval" / "results"
SCORES = ("accuracy", "levelFit", "clarity", "sourceQuality", "plainStyle")


@dataclass
class CourseResult:
    name: str
    status: str  # succeeded, failed, needs_input
    seconds: float
    tokens_in: int = 0
    tokens_out: int = 0
    failure: str | None = None
    warnings: int = 0
    checks: list[CheckResult] = field(default_factory=list)
    rubric: dict[str, Any] | None = None  # the sample lesson's scores
    # With --rubric all: each module 1 lesson's scores, and the mean of each score over them.
    rubric_lessons: dict[str, dict[str, Any]] | None = None
    rubric_mean: dict[str, float] | None = None
    # Estimated USD from providers.yaml prices: the build, per stage and per prompt; grading separately.
    cost_usd: float = 0
    cost_by_stage: dict[str, float] = field(default_factory=dict)
    cost_by_prompt: dict[str, float] = field(default_factory=dict)
    rubric_cost_usd: float = 0
    repairs: int = 0
    cutoff_retries: int = 0
    critic_rounds: list[dict[str, Any]] = field(default_factory=list)  # counts per review
    # Every critic review's issues with their text (eval runs only; learner jobs keep counts only).
    critic_issues: list[dict[str, Any]] = field(default_factory=list)
    # Set for a replay run: the saved stages it started from and the first stage it ran again. Its costs
    # cover only the stages it ran.
    replay: dict[str, str] | None = None

    @property
    def passed(self) -> bool:
        return self.status == "succeeded" and all(c.outcome != "fail" for c in self.checks)


@dataclass
class EvalSetup:
    settings: Settings
    provider: LLMProvider
    adapters: list[SourceAdapter]
    http: httpx.AsyncClient
    network: bool  # live sources, link verification and link checks
    mock_content: bool  # the FakeProvider wrote the course
    rubric: bool = False
    rubric_all: bool = False  # grade every written module 1 lesson, not just the sample lesson
    today: date = field(default_factory=date.today)
    replay: Replay | None = None  # start from saved stages instead of building from the brief


class ReplayError(ValueError):
    """The saved stages can't be replayed: missing, from another brief, or incomplete."""


@dataclass(frozen=True)
class Replay:
    """A replay run: each course starts from `folder/<name>.json` (saved with --save-stages) and runs again
    from `rerun_from` on, so two arms can be compared on the same curriculum, sources and outline."""

    folder: Path
    rerun_from: StageName


def saved_stages(golden: Golden, replay: Replay) -> dict[str, Any]:
    """The saved entries of the stages before `replay.rerun_from`, checked against the golden brief."""
    path = replay.folder / f"{golden.name}.json"
    if not path.is_file():
        raise ReplayError(f"{path} doesn't exist; save stages with --save-stages first")
    data = json.loads(path.read_text())
    if data.get("brief") != golden.brief.model_dump(mode="json", by_alias=True):
        raise ReplayError(f"{golden.name}: the golden brief changed since {path} was saved")
    before = STAGE_ORDER[: STAGE_ORDER.index(replay.rerun_from)]
    stages: dict[str, Any] = data.get("stages") or {}
    if missing := [stage for stage in before if stage not in stages]:
        raise ReplayError(f"{path} has no saved output for {', '.join(missing)}")
    return {stage: stages[stage] for stage in before}


def stages_file(golden: Golden, stages: dict[str, Any]) -> str:
    """What --save-stages writes for one course: the brief (to check replays against) and every stage."""
    return json.dumps({"brief": golden.brief.model_dump(mode="json", by_alias=True), "stages": stages})


async def build(
    golden: Golden, setup: EvalSetup
) -> tuple[CourseResult, CoursePackage | None, dict[str, Any]]:
    """Builds one golden brief (or replays it from saved stages). Returns the result, the package and every
    stage's saved entry, the replayed ones included."""
    meter = UsageMeter.from_settings(setup.settings)
    job_id = f"eval-{golden.name}"
    recorder = RecordingProvider(setup.provider, job_id)
    ctx = BuildContext(
        job_id=job_id,
        brief=golden.brief,
        provider=MeteredProvider(recorder, meter),
        meter=meter,
        http=setup.http,
        cache=MemoryCache(),
        settings=setup.settings,
        adapters=setup.adapters,
        verify_links=setup.network,
        today=setup.today,
        cache_warmup_seconds=CACHE_WARMUP_SECONDS if setup.network else 0.0,
        review_log=[],
    )
    saved = saved_stages(golden, setup.replay) if setup.replay is not None else {}
    store = MemoryStageStore()
    start = time.perf_counter()
    status = await run_stages(ctx, store, STAGES, saved) or "cancelled"
    stages = {**saved, **store.stages}
    result = CourseResult(
        name=golden.name,
        status=status,
        seconds=round(time.perf_counter() - start, 1),
        tokens_in=store.tokens[0],
        tokens_out=store.tokens[1],
        failure=f"{store.failed[0]}: {store.failed[1]}" if store.failed else None,
    )
    models, searches = load_prices(setup.settings.providers_config)
    usage = summarize(job_id, recorder.take(), models, searches)
    result.cost_usd = usage.total.estimated_cost_usd
    result.cost_by_stage = {g.name: g.estimated_cost_usd for g in usage.stages}
    result.cost_by_prompt = {g.name: g.estimated_cost_usd for g in usage.prompts}
    result.repairs, result.cutoff_retries = usage.total.repairs, usage.total.cutoff_retries
    critic = ctx.outputs.get("critic")
    if isinstance(critic, dict):
        result.critic_rounds = list(critic.get("roundStats", []))
    result.critic_issues = list(ctx.review_log or [])
    if setup.replay is not None:
        result.replay = {"from": str(setup.replay.folder), "rerunFrom": setup.replay.rerun_from}
    if store.package is None:
        return result, None, stages
    pkg = CoursePackage.model_validate(store.package)
    result.warnings = len(pkg.build_report.warnings)
    result.checks = await run_checks(
        pkg, golden, http=setup.http if setup.network else None, mock_content=setup.mock_content
    )
    if setup.rubric or setup.rubric_all:
        grader = RecordingProvider(setup.provider, f"{job_id}-rubric")
        written = [lesson for lesson in pkg.modules[0].lessons if lesson.body_markdown]
        graded = written if setup.rubric_all else written[:1]
        scores = {
            lesson.id: (await grade(pkg, golden, grader, lesson)).model_dump(by_alias=True)
            for lesson in graded
        }
        if scores:
            result.rubric = scores[graded[0].id]
        if setup.rubric_all:
            result.rubric_lessons = scores
            result.rubric_mean = rubric_mean(list(scores.values()))
        result.rubric_cost_usd = summarize(job_id, grader.take(), models, searches).total.estimated_cost_usd
    return result, pkg, stages


LOW_ACCURACY = 2  # the rubric's score for a lesson with a factual error


def low_accuracy(rubric_lessons: dict[str, dict[str, Any]] | None) -> list[str]:
    """Ids of graded lessons whose accuracy score shows a factual error."""
    return [lid for lid, s in (rubric_lessons or {}).items() if s.get("accuracy", 5) <= LOW_ACCURACY]


def rubric_mean(scores: list[dict[str, Any]]) -> dict[str, float]:
    """The mean of each rubric score over the graded lessons."""
    return {
        key: round(sum(s[key] for s in scores) / len(scores), 2)
        for key in SCORES
        if scores and all(isinstance(s.get(key), int | float) for s in scores)
    }


async def grade(
    pkg: CoursePackage, golden: Golden, provider: LLMProvider, lesson: Lesson | None = None
) -> EvalRubric:
    """The model-graded rubric for one lesson; by default the sample lesson (module 1's first written one)."""
    if lesson is None:
        lesson = next(lesson for lesson in pkg.modules[0].lessons if lesson.body_markdown)
    cited = {ref.source_id for ref in lesson.source_refs}
    req = prompts.load("eval_rubric").request(
        {
            "level": golden.brief.level,
            "goal": golden.brief.goal,
            "course": {"title": pkg.course.title, "subject": pkg.course.subject, "level": pkg.course.level},
            "titles": [
                {
                    "module": m.title,
                    "objectives": [o.text for o in m.objectives],
                    "lessons": [les.title for les in m.lessons],
                }
                for m in pkg.modules
            ],
            "lesson": lesson,
            "sources": [s for s in pkg.sources if s.id in cited or s.is_core],
        }
    )
    rubric, _ = await complete_structured(provider, req, EvalRubric)
    return rubric


def to_json(results: list[CourseResult], *, provider: str, network: bool, today: date) -> dict[str, Any]:
    return {
        "date": today.isoformat(),
        "provider": provider,
        "network": network,
        "passed": all(r.passed for r in results),
        "courses": [{**asdict(r), "passed": r.passed} for r in results],
    }


def previous_results(directory: Path, current: Path) -> dict[str, Any] | None:
    """The newest other course-build run in the folder (style-eval results and other files are skipped)."""
    for path in sorted((p for p in directory.glob("*.json") if p.name != current.name), reverse=True):
        try:
            data = json.loads(path.read_text())
        except ValueError:
            continue
        if isinstance(data, dict) and "courses" in data and "date" in data:
            return data
    return None


def compare(current: dict[str, Any], previous: dict[str, Any] | None) -> list[str]:
    """Plain lines describing what changed since the previous run."""
    if previous is None:
        return ["No previous run to compare with."]
    lines = [f"Compared with {previous['date']} ({previous['provider']}):"]
    before = {c["name"]: c for c in previous.get("courses", [])}
    for course in current["courses"]:
        old = before.get(course["name"])
        if old is None:
            lines.append(f"  {course['name']}: new")
            continue
        changes = []
        if old["status"] != course["status"]:
            changes.append(f"status {old['status']} -> {course['status']}")
        old_checks = {c["name"]: c["outcome"] for c in old.get("checks", [])}
        changes += [
            f"{c['name']} {old_checks[c['name']]} -> {c['outcome']}"
            for c in course["checks"]
            if c["name"] in old_checks and old_checks[c["name"]] != c["outcome"]
        ]
        if old.get("warnings") != course["warnings"]:
            changes.append(f"warnings {old.get('warnings')} -> {course['warnings']}")
        old_from = (old.get("replay") or {}).get("rerunFrom", "brief")
        new_from = (course.get("replay") or {}).get("rerunFrom", "brief")
        if old_from != new_from:
            changes.append(f"costs cover different stages (from {old_from} vs from {new_from})")
        old_cost, new_cost = old.get("cost_usd"), course.get("cost_usd")
        if old_cost and new_cost is not None and old_cost != new_cost:
            change = (new_cost - old_cost) / old_cost * 100
            changes.append(f"cost ${old_cost:.2f} -> ${new_cost:.2f} ({change:+.0f}%)")
            old_stages = old.get("cost_by_stage") or {}
            changes += [
                f"{stage} ${old_stages[stage]:.2f} -> ${value:.2f}"
                for stage, value in (course.get("cost_by_stage") or {}).items()
                if stage in old_stages and abs(old_stages[stage] - value) >= 0.01
            ]
        if old.get("rubric_lessons") and course.get("rubric_lessons"):
            low_before = low_accuracy(old["rubric_lessons"])
            low_after = low_accuracy(course["rubric_lessons"])
            if len(low_before) != len(low_after):
                changes.append(f"lessons with a factual error {len(low_before)} -> {len(low_after)}")
        if old.get("rubric_mean") and course.get("rubric_mean"):
            changes += [
                f"mean {key} {old['rubric_mean'][key]} -> {value}"
                for key, value in course["rubric_mean"].items()
                if key in old["rubric_mean"] and old["rubric_mean"][key] != value
            ]
        elif old.get("rubric") and course.get("rubric"):
            changes += [
                f"{key} {old['rubric'][key]} -> {value}"
                for key, value in course["rubric"].items()
                if key != "notes" and old["rubric"].get(key) != value
            ]
        lines.append(f"  {course['name']}: " + (", ".join(changes) if changes else "no change"))
    return lines


def summary(results: list[CourseResult]) -> list[str]:
    lines = []
    for r in results:
        mark = "PASS" if r.passed else "FAIL"
        lines.append(
            f"{mark} {r.name}: {r.status} in {r.seconds}s, {r.tokens_in}+{r.tokens_out} tokens, "
            f"{r.warnings} warnings"
        )
        stages = ", ".join(f"{name} ${value:.2f}" for name, value in r.cost_by_stage.items())
        lines.append(
            f"     cost ${r.cost_usd:.2f} ({stages}); {r.repairs} repairs, {r.cutoff_retries} cut-off retries"
            + (f"; grading ${r.rubric_cost_usd:.2f}" if r.rubric_cost_usd else "")
        )
        if r.critic_issues:
            issues = [i for review in r.critic_issues for i in review["issues"]]
            kinds = ", ".join(f"{k} {n}" for k, n in Counter(i["kind"] for i in issues).most_common())
            lines.append(f"     critic: {len(issues)} issues over {len(r.critic_issues)} reviews ({kinds})")
        if r.failure:
            lines.append(f"     {r.failure}")
        lines += [f"     {c.outcome:4} {c.name}: {c.detail}" for c in r.checks]
        if r.rubric_mean:
            means = ", ".join(f"{k} {v}" for k, v in r.rubric_mean.items())
            low = low_accuracy(r.rubric_lessons)
            lines.append(
                f"     rubric mean over {len(r.rubric_lessons or {})} lessons: {means}; "
                f"factual errors (accuracy {LOW_ACCURACY} or lower): {', '.join(low) if low else 'none'}"
            )
        elif r.rubric:
            scores = ", ".join(f"{k} {v}" for k, v in r.rubric.items() if k != "notes")
            lines.append(f"     rubric: {scores}")
    return lines
