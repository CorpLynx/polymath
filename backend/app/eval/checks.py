"""Automated checks for a built course, from the quality bar: schema, links and the denylist, gates covering
every objective, prerequisite order, the lesson format, time estimates, cards, and critique lessons in craft
courses. Each check passes, fails or is skipped (with a reason), and says why in one line."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

import httpx

from app.eval.golden import Golden
from app.package_check import GATE_MINUTES, check_package
from app.schemas.course_package import CoursePackage
from app.sources.cache import REQUEST_TIMEOUT, USER_AGENT
from app.sources.denylist import is_denied

Outcome = Literal["pass", "fail", "skip"]
URL = re.compile(r"https?://[^\s)<>\]\"']+")
PARALLEL_LINK_CHECKS = 8


@dataclass
class CheckResult:
    name: str
    outcome: Outcome
    detail: str = ""


def urls(pkg: CoursePackage) -> list[str]:
    """Every URL in the package: sources, their parts, figures, links and videos in lesson text."""
    found: list[str] = []
    for source in pkg.sources:
        found += [u for u in [source.url, *source.section_urls.values()] if u]
    for module in pkg.modules:
        for lesson in module.lessons:
            found += URL.findall(lesson.body_markdown or "")
    return list(dict.fromkeys(u.rstrip(".,;:") for u in found))


def check_schema(pkg: CoursePackage) -> CheckResult:
    report = check_package(pkg)
    if report.errors:
        return CheckResult("package_check", "fail", f"{len(report.errors)} errors, first: {report.errors[0]}")
    return CheckResult("package_check", "pass", f"no errors, {len(report.warnings)} warnings")


def check_denylist(pkg: CoursePackage) -> CheckResult:
    denied = [u for u in urls(pkg) if is_denied(u)]
    if denied:
        return CheckResult("denylist", "fail", f"{len(denied)} denied links, first: {denied[0]}")
    return CheckResult("denylist", "pass", f"{len(urls(pkg))} links, none denied")


async def check_links(pkg: CoursePackage, http: httpx.AsyncClient) -> CheckResult:
    """Every link answers with a success status (redirects followed)."""
    gate = asyncio.Semaphore(PARALLEL_LINK_CHECKS)

    async def broken(url: str) -> str | None:
        async with gate:
            try:
                response = await http.get(
                    url, headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT, follow_redirects=True
                )
            except httpx.HTTPError as exc:
                return f"{url} ({type(exc).__name__})"
        return None if response.status_code < 400 else f"{url} ({response.status_code})"

    links = urls(pkg)
    failures = [f for f in await asyncio.gather(*(broken(u) for u in links)) if f]
    if failures:
        return CheckResult(
            "links", "fail", f"{len(failures)} of {len(links)} links broken, first: {failures[0]}"
        )
    return CheckResult("links", "pass", f"all {len(links)} links resolve")


def check_gates(pkg: CoursePackage) -> CheckResult:
    """Every module has objectives; ready modules have a gate covering all of them, and cards in every
    lesson."""
    problems: list[str] = []
    for module in pkg.modules:
        objectives = {o.id for o in module.objectives}
        if not objectives:
            problems.append(f"{module.id} has no objectives")
        if module.content_status != "ready":
            continue
        gated = {q.objective_id for q in module.gate_quiz.questions} if module.gate_quiz else set()
        if missing := sorted(objectives - gated):
            problems.append(f"{module.id} gate misses {missing}")
        problems += [f"{lesson.id} has no cards" for lesson in module.lessons if not lesson.cards]
    if problems:
        return CheckResult("gates_and_cards", "fail", "; ".join(problems[:3]))
    ready = sum(1 for m in pkg.modules if m.content_status == "ready")
    return CheckResult("gates_and_cards", "pass", f"{ready} ready modules gated, every module has objectives")


def lesson_texts(pkg: CoursePackage) -> list[str]:
    """Each lesson's title and objective texts, lowercase, in course order."""
    texts = []
    for module in sorted(pkg.modules, key=lambda m: m.order):
        objectives = {o.id: o.text for o in module.objectives}
        for lesson in module.lessons:
            words = [lesson.title, *(objectives.get(o, "") for o in lesson.objective_ids)]
            texts.append(" ".join(words).lower())
    return texts


def first_mention(texts: list[str], terms: Iterable[str]) -> int | None:
    return next((i for i, text in enumerate(texts) if any(t in text for t in terms)), None)


def check_order(pkg: CoursePackage, golden: Golden) -> CheckResult:
    if not golden.order:
        return CheckResult("prerequisite_order", "skip", "no ordering rule for this course")
    texts = lesson_texts(pkg)
    problems = []
    for before, after in golden.order:
        first, second = first_mention(texts, before), first_mention(texts, after)
        if first is None or second is None:
            missing = before if first is None else after
            problems.append(f"no lesson mentions {' or '.join(missing)}")
        elif first >= second:
            problems.append(
                f"'{after[0]}' (lesson {second + 1}) comes before '{before[0]}' (lesson {first + 1})"
            )
    if problems:
        return CheckResult("prerequisite_order", "fail", "; ".join(problems))
    return CheckResult("prerequisite_order", "pass", f"{len(golden.order)} ordering rules hold")


def check_lesson_format(pkg: CoursePackage) -> CheckResult:
    errors = [
        e for e in check_package(pkg).errors if ": line " in e or "lesson has no" in e or "Objective" in e
    ]
    if errors:
        return CheckResult("lesson_format", "fail", f"{len(errors)} format errors, first: {errors[0]}")
    written = sum(1 for m in pkg.modules for lesson in m.lessons if lesson.body_markdown)
    return CheckResult("lesson_format", "pass", f"{written} written lessons are valid")


def check_hours(pkg: CoursePackage) -> CheckResult:
    minutes = sum(GATE_MINUTES + sum(lesson.est_minutes for lesson in m.lessons) for m in pkg.modules)
    hours = pkg.course.estimated_hours
    off = abs(hours * 60 - minutes) / minutes if minutes else 0
    detail = f"estimated {hours} h, lessons and gates {minutes / 60:.1f} h ({off:.0%} apart)"
    return CheckResult("hours", "pass" if off <= 0.25 else "fail", detail)


def check_craft(pkg: CoursePackage, golden: Golden) -> CheckResult:
    if not golden.craft:
        return CheckResult("critique_lessons", "skip", "not a craft course")
    kinds = [lesson.kind for m in pkg.modules for lesson in m.lessons]
    projects, critiques = kinds.count("project"), kinds.count("critique")
    detail = f"{projects} projects, {critiques} critique lessons"
    return CheckResult("critique_lessons", "pass" if projects and critiques else "fail", detail)


async def run_checks(
    pkg: CoursePackage, golden: Golden, *, http: httpx.AsyncClient | None, mock_content: bool
) -> list[CheckResult]:
    """All checks. Without `http` links aren't fetched; with mock content the topic checks are skipped,
    because the FakeProvider writes the same generic course for every brief."""
    results = [check_schema(pkg), check_denylist(pkg)]
    if http is None:
        results.append(CheckResult("links", "skip", "no network"))
    else:
        results.append(await check_links(pkg, http))
    results += [check_gates(pkg), check_lesson_format(pkg), check_hours(pkg)]
    if mock_content:
        results += [
            CheckResult("prerequisite_order", "skip", "mock content"),
            CheckResult("critique_lessons", "skip", "mock content"),
        ]
    else:
        results += [check_order(pkg, golden), check_craft(pkg, golden)]
    return results
