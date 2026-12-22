"""The JSON Schema contract between backend and app.

python -m app.contract write    regenerate shared/course.schema.json
python -m app.contract check    exit 1 if the committed file is out of date (CI)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from app.schemas.course_package import CoursePackage

REPO = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO / "shared" / "course.schema.json"


def course_schema() -> dict[str, Any]:
    schema = CoursePackage.model_json_schema(by_alias=True, mode="serialization")
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "https://github.com/CorpLynx/polymath/shared/course.schema.json"
    return schema


def render() -> str:
    return json.dumps(course_schema(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    command = argv[0] if argv else "check"
    if command == "write":
        SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
        SCHEMA_PATH.write_text(render())
        print(f"wrote {SCHEMA_PATH.relative_to(REPO)}")
        return 0
    if command == "check":
        current = SCHEMA_PATH.read_text() if SCHEMA_PATH.exists() else ""
        if current != render():
            print(f"{SCHEMA_PATH.relative_to(REPO)} is out of date: run `python -m app.contract write`")
            return 1
        print("schema up to date")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
