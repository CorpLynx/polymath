"""Does the critic catch aphoristic writing? Runs the real critic on two fixture lessons several times:

- eval/fixtures/style_bad_lesson.md must get style issues on its title, its objective and at least three
  headings;
- eval/fixtures/style_good_lesson.md must get no style issues.

The fixtures' custom blocks (fenced lesson blocks such as `check`, and `:::` blocks) and `{{file}}` lines are
left out; the rest becomes a one-lesson draft in the critic's usual input.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.lessonformat import FENCE, KNOWN_BLOCKS
from app.pipeline import prompts
from app.providers.base import LLMProvider
from app.providers.structured import complete_structured
from app.schemas.course_package import Lesson, Objective
from app.schemas.pipeline import CriticIssue, CriticReport

FIXTURES = Path(__file__).resolve().parents[2] / "eval" / "fixtures"
FILE_LINE = re.compile(r"\{\{\s*file\b[^}]*\}\}")
LESSON_ID, OBJECTIVE_ID = "m1-l1", "obj-1"


@dataclass
class Fixture:
    name: str
    title: str
    objective: str
    headings: list[str]
    body: str
    expect_issues: bool


@dataclass
class StyleRun:
    issues: list[CriticIssue]
    error: str | None = None

    @property
    def style(self) -> list[CriticIssue]:
        return [i for i in self.issues if i.kind == "style"]

    def flagged(self, part: str) -> int:
        return sum(1 for i in self.style if i.part == part)


@dataclass
class FixtureResult:
    fixture: Fixture
    runs: list[StyleRun] = field(default_factory=list)

    def run_passed(self, run: StyleRun) -> bool:
        if run.error:
            return False
        if not self.fixture.expect_issues:
            return not run.style
        return run.flagged("title") >= 1 and run.flagged("objective") >= 1 and run.flagged("heading") >= 3


def strip_custom(markdown: str) -> str:
    """Drops fenced lesson blocks (check, video, callout, ...), `:::` blocks and `{{file}}` lines; ordinary
    code blocks stay."""
    out: list[str] = []
    lines = markdown.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        fence = FENCE.match(line)
        info = fence.group("info").strip().split()[0] if fence and fence.group("info").strip() else ""
        if fence and info in KNOWN_BLOCKS:
            marker = fence.group("marker")
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(marker[:3]):
                i += 1
            i += 1
            continue
        if line.strip().startswith(":::"):
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(":::"):
                i += 1
            i += 1
            continue
        if not FILE_LINE.search(line):
            out.append(line)
        i += 1
    return "\n".join(out).strip() + "\n"


def parse_fixture(path: Path, *, expect_issues: bool) -> Fixture:
    text = strip_custom(path.read_text(encoding="utf-8"))
    title = next((ln[2:].strip() for ln in text.splitlines() if ln.startswith("# ")), path.stem)
    objective = next(
        (ln.split(":", 1)[1].strip() for ln in text.splitlines() if ln.lower().startswith("objective:")), ""
    )
    headings = [ln.lstrip("#").strip() for ln in text.splitlines() if re.match(r"^#{2,4}\s", ln)]
    body = "\n".join(ln for ln in text.splitlines() if not ln.startswith("# ")).strip()
    if objective and not body.lower().startswith("objective:"):
        body = f"Objective: {objective}\n\n{body}"
    return Fixture(path.stem, title, objective, headings, body, expect_issues)


def critic_values(fixture: Fixture) -> dict[str, Any]:
    objective = Objective(id=OBJECTIVE_ID, text=fixture.objective or fixture.title, bloom_level="understand")
    lesson = Lesson(
        id=LESSON_ID,
        kind="read",
        title=fixture.title,
        est_minutes=15,
        objective_ids=[OBJECTIVE_ID],
        body_markdown=fixture.body,
    )
    outline = {
        "title": fixture.title,
        "modules": [
            {
                "id": "m1",
                "title": fixture.title,
                "objectiveIds": [OBJECTIVE_ID],
                "lessons": [
                    {"id": LESSON_ID, "kind": "read", "title": fixture.title, "objectiveIds": [OBJECTIVE_ID]}
                ],
            }
        ],
    }
    return {
        "level": "beginner",
        "goal": "Understand the topic well enough to use it at work",
        "brief": {"topic": fixture.title, "level": "beginner"},
        "objectives": {"objectives": [objective]},
        "draft": {"outline": outline, "module1": [lesson], "module1Gate": None},
        "sources": [],
        "validator_report": {"errors": [], "warnings": []},
    }


async def review_once(provider: LLMProvider, fixture: Fixture) -> StyleRun:
    req = prompts.load("critic").request(critic_values(fixture))
    try:
        report, _ = await complete_structured(provider, req, CriticReport)
    except Exception as exc:
        return StyleRun([], error=type(exc).__name__)
    return StyleRun(report.issues)


async def run_style_eval(provider: LLMProvider, runs: int, folder: Path = FIXTURES) -> list[FixtureResult]:
    fixtures = [
        parse_fixture(folder / "style_bad_lesson.md", expect_issues=True),
        parse_fixture(folder / "style_good_lesson.md", expect_issues=False),
    ]
    results = []
    for fixture in fixtures:
        done = await asyncio.gather(*(review_once(provider, fixture) for _ in range(runs)))
        results.append(FixtureResult(fixture, list(done)))
    return results


def style_summary(results: list[FixtureResult]) -> list[str]:
    lines = []
    for r in results:
        passed = sum(1 for run in r.runs if r.run_passed(run))
        want = "title, objective and 3+ headings flagged" if r.fixture.expect_issues else "no style issues"
        lines.append(f"{r.fixture.name}: {passed}/{len(r.runs)} runs passed ({want})")
        for n, run in enumerate(r.runs, start=1):
            if run.error:
                lines.append(f"  run {n}: error {run.error}")
                continue
            lines.append(
                f"  run {n}: {len(run.style)} style issues (title {run.flagged('title')}, "
                f"objective {run.flagged('objective')}, headings {run.flagged('heading')}, "
                f"body {run.flagged('body')}), {len(run.issues) - len(run.style)} other"
            )
    return lines


def style_json(results: list[FixtureResult]) -> dict[str, Any]:
    return {
        r.fixture.name: [
            {
                "passed": r.run_passed(run),
                "error": run.error,
                "styleIssues": [i.model_dump(by_alias=True) for i in run.style],
                "otherIssues": len(run.issues) - len(run.style),
            }
            for run in r.runs
        ]
        for r in results
    }
