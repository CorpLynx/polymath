"""Does the fact check catch mistakes? Runs the real fact_check prompt several times on two versions of one
lesson (eval/fixtures/accuracy_lesson.yaml):
- the lesson as written, which is correct: no run may report anything, since the pipeline fixes every
  fact-check finding, minor ones included, and a false alarm would rewrite a correct lesson;
- the lesson with every mistake in accuracy_plants.yaml planted (a wrong answer key, an arithmetic slip, a
  count that doesn't match, a wrong quiz key, a wrong card, a false claim, a wrong solution): every run must
  catch every one with a finding that quotes or names it.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app.eval.style import FIXTURES
from app.pipeline import prompts
from app.providers.base import LLMProvider
from app.providers.structured import complete_structured
from app.schemas.course_package import Lesson, Objective
from app.schemas.pipeline import FactCheckReport, FactIssue

LESSON_FILE = "accuracy_lesson.yaml"
PLANTS_FILE = "accuracy_plants.yaml"


@dataclass(frozen=True)
class Plant:
    id: str
    kind: str
    find: str
    replace: str
    markers: tuple[str, ...]
    items: tuple[str, ...] = ()

    def caught_by(self, issue: FactIssue) -> bool:
        text = f"{issue.quote} {issue.problem} {issue.correction}".lower()
        return issue.item_id in self.items or any(marker.lower() in text for marker in self.markers)


@dataclass
class AccuracyRun:
    findings: list[dict[str, Any]]  # everything the run reported (the pipeline fixes all of it)
    caught: list[str] = field(default_factory=list)  # planted mistakes found (empty for the clean lesson)
    missed: list[str] = field(default_factory=list)


@dataclass
class AccuracyResult:
    plants: list[Plant]
    clean: list[AccuracyRun]
    planted: list[AccuracyRun]

    @property
    def passed(self) -> bool:
        return all(not run.findings for run in self.clean) and all(not run.missed for run in self.planted)


def load_plants(folder: Path) -> list[Plant]:
    entries = yaml.safe_load((folder / PLANTS_FILE).read_text())
    return [
        Plant(
            e["id"],
            e["kind"],
            e["find"],
            e["replace"],
            tuple(str(m) for m in e.get("markers") or []),
            tuple(str(i) for i in e.get("items") or []),
        )
        for e in entries
    ]


def plant(text: str, plants: list[Plant]) -> str:
    """The lesson file's text with every mistake planted. Each `find` must occur exactly once."""
    for p in plants:
        if text.count(p.find) != 1:
            raise ValueError(f"{PLANTS_FILE}: {p.id}'s text occurs {text.count(p.find)} times in the lesson")
        text = text.replace(p.find, p.replace)
    return text


def check_values(text: str) -> dict[str, Any]:
    """The fact_check prompt's values for a lesson file, as the critic stage builds them."""
    data = yaml.safe_load(text)
    lesson = Lesson.model_validate(data["lesson"])
    objective = Objective(id=lesson.objective_ids[0], text=data["objective"], bloom_level="apply")
    return {
        "level": data["level"],
        "goal": data["goal"],
        "objectives": [objective],
        "sources": [],
        "source_text": [],
        "item_kind": "one lesson",
        "item": lesson,
    }


async def check_once(provider: LLMProvider, values: dict[str, Any], plants: list[Plant]) -> AccuracyRun:
    req = prompts.load("fact_check").request(values)
    report, _ = await complete_structured(provider, req, FactCheckReport)
    run = AccuracyRun(findings=[issue.model_dump(mode="json", by_alias=True) for issue in report.issues])
    for p in plants:
        (run.caught if any(p.caught_by(issue) for issue in report.issues) else run.missed).append(p.id)
    return run


async def run_accuracy_eval(provider: LLMProvider, runs: int, folder: Path = FIXTURES) -> AccuracyResult:
    text = (folder / LESSON_FILE).read_text()
    plants = load_plants(folder)
    clean_values, planted_values = check_values(text), check_values(plant(text, plants))
    clean = await asyncio.gather(*(check_once(provider, clean_values, []) for _ in range(runs)))
    planted = await asyncio.gather(*(check_once(provider, planted_values, plants) for _ in range(runs)))
    return AccuracyResult(plants=plants, clean=list(clean), planted=list(planted))


def accuracy_summary(result: AccuracyResult) -> list[str]:
    runs = len(result.planted)
    lines = [f"planted mistakes ({runs} runs, every one must be caught in every run):"]
    for p in result.plants:
        caught = sum(p.id in run.caught for run in result.planted)
        lines.append(f"  {'ok  ' if caught == runs else 'MISS'} {p.id}: {caught}/{runs} ({p.kind})")
    clean_ok = sum(1 for run in result.clean if not run.findings)
    lines.append(f"clean lesson: {clean_ok}/{len(result.clean)} runs with no findings")
    for run in result.clean:
        lines += [
            f"  flagged ({issue['severity']}): {issue['quote']!r}: {issue['problem']}"
            for issue in run.findings
        ]
    lines.append("PASS" if result.passed else "FAIL")
    return lines


def accuracy_json(result: AccuracyResult) -> dict[str, Any]:
    return {
        "passed": result.passed,
        "plants": [{"id": p.id, "kind": p.kind} for p in result.plants],
        "planted": [run.__dict__ for run in result.planted],
        "clean": [run.__dict__ for run in result.clean],
    }
