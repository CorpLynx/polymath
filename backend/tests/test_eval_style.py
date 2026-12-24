"""The style eval: fixture parsing (custom blocks and {{file}} lines left out) and what counts as a pass."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.eval.style import FIXTURES, parse_fixture, run_style_eval, strip_custom
from app.providers.fake import FakeProvider

pytestmark = pytest.mark.anyio

BAD = """# The VPC is a router you never log in to

Objective: never get surprised by networking again.

{{file: diagrams/vpc.png}}

## AZ names lie

An address plan is a promise, and the code has to keep it.

```check
type: mcq
prompt: "Which?"
```

::: note
A custom block.
:::

```python
print("kept")
```
"""


def test_custom_blocks_and_file_lines_are_left_out() -> None:
    text = strip_custom(BAD)
    assert "{{file" not in text and "```check" not in text and "custom block" not in text
    assert 'print("kept")' in text


def test_a_fixture_becomes_a_title_objective_headings_and_body(tmp_path: Path) -> None:
    path = tmp_path / "style_bad_lesson.md"
    path.write_text(BAD)
    fixture = parse_fixture(path, expect_issues=True)
    assert fixture.title == "The VPC is a router you never log in to"
    assert fixture.objective == "never get surprised by networking again."
    assert fixture.headings == ["AZ names lie"]
    assert fixture.body.startswith("Objective: never get surprised")


async def test_passing_needs_the_title_objective_and_three_headings_or_nothing(tmp_path: Path) -> None:
    bad_text = BAD + "\n## Forget the switch\n\nText.\n\n## Why count breaks networks\n\nText.\n"
    (tmp_path / "style_bad_lesson.md").write_text(bad_text)
    (tmp_path / "style_good_lesson.md").write_text(
        "# VPC routing\n\nObjective: plan subnets.\n\n## Subnets\n"
    )

    def issue(part: str) -> dict[str, str]:
        return {
            "itemId": "m1-l1",
            "severity": "major",
            "kind": "style",
            "part": part,
            "problem": "p",
            "fix": "f",
        }

    three = {**issue("heading"), "problem": "Forget the switch, AZ names lie and Why count breaks networks"}
    caught = {"issues": [issue("title"), issue("objective"), three], "summary": "s"}
    missed = {"issues": [issue("title"), issue("heading")], "summary": "s"}
    clean = {"issues": [], "summary": "fine"}
    flagged_good = {"issues": [issue("body")], "summary": "s"}
    provider = FakeProvider(script={"critic": [caught, missed, clean, flagged_good]})
    bad, good = await run_style_eval(provider, 2, tmp_path)
    assert [bad.run_passed(r) for r in bad.runs] == [True, False]
    assert [good.run_passed(r) for r in good.runs] == [True, False]


def test_the_fixtures_front_matter_gives_title_and_objective() -> None:
    fixture = parse_fixture(FIXTURES / "style_bad_lesson.md", expect_issues=True)
    assert fixture.title == "The VPC is a router you never log in to"
    assert fixture.objective.startswith("Predict any next hop")
    assert fixture.headings[0] == "Forget the switch" and "AZ names lie" in fixture.headings
    assert "```quote" not in fixture.body and "{{file" not in fixture.body and "```check" not in fixture.body
    good = parse_fixture(FIXTURES / "style_good_lesson.md", expect_issues=False)
    assert good.title == "VPC routing and subnet planning" and good.body.startswith(
        "Objective: Explain how VPC"
    )
