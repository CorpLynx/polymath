"""Build the bundled sample courses from their authoring sources.

    uv run python -m tools.build_sample_course           write ios/Polymath/Resources/Sample*.json
    uv run python -m tools.build_sample_course --check   exit 1 if a committed JSON is out of date

Source: shared/fixtures/<name>/course.yaml plus lessons/<lesson id>.md for ready modules.
Each result must pass the schema and check_package with no errors and no warnings.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml

from app.package_check import PackageReport, check_package
from app.schemas.course_package import CoursePackage

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "shared" / "fixtures"
RESOURCES = REPO / "ios" / "Polymath" / "Resources"
# fixture folder -> bundled file
SAMPLES = {"intro-chemistry": "SampleCourse.json", "beginner-latin": "SampleLatin.json"}
SOURCE_DIR = FIXTURES / "intro-chemistry"
OUTPUT = RESOURCES / SAMPLES["intro-chemistry"]


def build(source_dir: Path = SOURCE_DIR) -> tuple[CoursePackage, PackageReport]:
    raw: dict[str, Any] = yaml.safe_load((source_dir / "course.yaml").read_text())
    for module in raw["modules"]:
        for lesson in module["lessons"]:
            body = source_dir / "lessons" / f"{lesson['id']}.md"
            if module["content_status"] == "ready":
                lesson["body_markdown"] = body.read_text()
            elif body.exists():
                raise ValueError(f"{body.name}: module {module['id']} is pending, so it ships without bodies")
            # The sample course is written by people, from the cited sources.
            lesson["is_ai_written"] = False
    package = CoursePackage.model_validate(raw)
    return package, check_package(package)


def render(package: CoursePackage) -> str:
    return package.model_dump_json(indent=2) + "\n"


def main(argv: list[str]) -> int:
    status = 0
    for folder, filename in SAMPLES.items():
        output = RESOURCES / filename
        package, report = build(FIXTURES / folder)
        for warning in report.warnings:
            print(f"{folder}: warning: {warning}")
        for error in report.errors:
            print(f"{folder}: error: {error}")
        if report.errors or report.warnings:
            status = 1
            continue
        text = render(package)
        if "--check" in argv:
            if not output.exists() or output.read_text() != text:
                rel = output.relative_to(REPO)
                print(f"{rel} is out of date: run `uv run python -m tools.build_sample_course`")
                status = 1
            continue
        output.write_text(text)
        lessons = sum(len(m.lessons) for m in package.modules)
        cards = sum(len(lesson.cards) for m in package.modules for lesson in m.lessons)
        counts = f"{len(package.modules)} modules, {lessons} lessons, {cards} cards"
        print(f"wrote {output.relative_to(REPO)}: {counts}")
    if "--check" in argv and status == 0:
        print("sample courses up to date")
    return status


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
