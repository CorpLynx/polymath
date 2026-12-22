"""Build the bundled sample course from its authoring source.

    uv run python -m tools.build_sample_course           write ios/Polymath/Resources/SampleCourse.json
    uv run python -m tools.build_sample_course --check   exit 1 if the committed JSON is out of date

Source: shared/fixtures/intro-chemistry/course.yaml plus lessons/<lesson id>.md for ready modules.
The result must pass the schema and check_package with no errors and no warnings.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml

from app.package_check import PackageReport, check_package
from app.schemas.course_package import CoursePackage

REPO = Path(__file__).resolve().parents[2]
SOURCE_DIR = REPO / "shared" / "fixtures" / "intro-chemistry"
OUTPUT = REPO / "ios" / "Polymath" / "Resources" / "SampleCourse.json"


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
    package, report = build()
    for warning in report.warnings:
        print(f"warning: {warning}")
    for error in report.errors:
        print(f"error: {error}")
    if report.errors or report.warnings:
        return 1
    text = render(package)
    if "--check" in argv:
        if not OUTPUT.exists() or OUTPUT.read_text() != text:
            print(
                f"{OUTPUT.relative_to(REPO)} is out of date: run `uv run python -m tools.build_sample_course`"
            )
            return 1
        print("sample course up to date")
        return 0
    OUTPUT.write_text(text)
    lessons = sum(len(m.lessons) for m in package.modules)
    cards = sum(len(lesson.cards) for m in package.modules for lesson in m.lessons)
    print(
        f"wrote {OUTPUT.relative_to(REPO)}: {len(package.modules)} modules, {lessons} lessons, {cards} cards"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
