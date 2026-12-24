"""Builds the golden briefs, checks each package, saves the results and compares them with the previous run.

Builds run in this process with the same stages as the worker, without a database or queue. With
`--no-network` they use the FakeProvider and the fixed sources (the CI smoke run); otherwise the configured
provider, the real source adapters and live link checks.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from app.config import Settings
from app.eval.checks import CheckResult, run_checks
from app.eval.golden import Golden
from app.pipeline import prompts
from app.pipeline.build import CACHE_WARMUP_SECONDS, STAGES
from app.pipeline.context import BuildContext
from app.pipeline.runner import MemoryStageStore, run_stages
from app.providers.base import LLMProvider
from app.providers.structured import complete_structured
from app.providers.usage import MeteredProvider, UsageMeter
from app.schemas.course_package import CoursePackage
from app.schemas.evaluation import EvalRubric
from app.sources.base import SourceAdapter
from app.sources.cache import MemoryCache

RESULTS_DIR = Path(__file__).resolve().parents[2] / "eval" / "results"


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
    rubric: dict[str, Any] | None = None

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
    today: date = field(default_factory=date.today)


async def build(golden: Golden, setup: EvalSetup) -> tuple[CourseResult, CoursePackage | None]:
    meter = UsageMeter.from_settings(setup.settings)
    ctx = BuildContext(
        job_id=f"eval-{golden.name}",
        brief=golden.brief,
        provider=MeteredProvider(setup.provider, meter),
        meter=meter,
        http=setup.http,
        cache=MemoryCache(),
        settings=setup.settings,
        adapters=setup.adapters,
        verify_links=setup.network,
        today=setup.today,
        cache_warmup_seconds=CACHE_WARMUP_SECONDS if setup.network else 0.0,
    )
    store = MemoryStageStore()
    start = time.perf_counter()
    status = await run_stages(ctx, store, STAGES, {}) or "cancelled"
    result = CourseResult(
        name=golden.name,
        status=status,
        seconds=round(time.perf_counter() - start, 1),
        tokens_in=store.tokens[0],
        tokens_out=store.tokens[1],
        failure=f"{store.failed[0]}: {store.failed[1]}" if store.failed else None,
    )
    if store.package is None:
        return result, None
    pkg = CoursePackage.model_validate(store.package)
    result.warnings = len(pkg.build_report.warnings)
    result.checks = await run_checks(
        pkg, golden, http=setup.http if setup.network else None, mock_content=setup.mock_content
    )
    if setup.rubric:
        result.rubric = (await grade(pkg, golden, setup.provider)).model_dump(by_alias=True)
    return result, pkg


async def grade(pkg: CoursePackage, golden: Golden, provider: LLMProvider) -> EvalRubric:
    """The model-graded rubric for the sample lesson (module 1's first written lesson)."""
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
        if old.get("rubric") and course.get("rubric"):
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
        if r.failure:
            lines.append(f"     {r.failure}")
        lines += [f"     {c.outcome:4} {c.name}: {c.detail}" for c in r.checks]
        if r.rubric:
            scores = ", ".join(f"{k} {v}" for k, v in r.rubric.items() if k != "notes")
            lines.append(f"     rubric: {scores}")
    return lines
