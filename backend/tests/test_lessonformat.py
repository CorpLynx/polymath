from __future__ import annotations

import pytest

from app.lessonformat import validate_lesson

SPEC_EXAMPLE = """Objective: balance a combustion reaction by counting atoms.

## Counting atoms

Hydrogen burns in oxygen: $\\ce{H2 + O2 -> H2O}$ is unbalanced [[cite:openstax-chem2e @ ch. 4.1]].

```check
type: mcq
prompt: Which coefficients balance H2 + O2 -> H2O?
options: ["1, 1, 1", "2, 1, 2", "1, 2, 2"]
answer: "2, 1, 2"
explanation: Two water molecules need four H atoms and two O atoms.
objective: obj-balance-equations
```
"""

SOURCES = {"openstax-chem2e"}
OBJECTIVES = {"obj-balance-equations"}


def check(md: str) -> list[str]:
    return validate_lesson(md, source_ids=SOURCES, objective_ids=OBJECTIVES).errors


def lesson(block: str, prose: str = "") -> str:
    return f"Objective: do a thing.\n\n## Section\n\n{prose}\n\n{block}\n"


def test_spec_example_is_valid_but_short() -> None:
    report = validate_lesson(SPEC_EXAMPLE, source_ids=SOURCES, objective_ids=OBJECTIVES)
    assert report.errors == []
    assert report.cited_sources == {"openstax-chem2e"}
    assert report.objective_refs == {"obj-balance-equations"}
    assert report.warnings and "words" in report.warnings[0]


def test_long_enough_lesson_has_no_warnings() -> None:
    md = SPEC_EXAMPLE + "\n" + ("Atoms are conserved in every reaction we balance. " * 90)
    assert validate_lesson(md, source_ids=SOURCES, objective_ids=OBJECTIVES).warnings == []


@pytest.mark.parametrize(
    ("md", "fragment"),
    [
        ("## Section\n\ntext", "must open with"),
        ("Objective: x\n\nno sections", "no '##' sections"),
        ("Objective: x\n\n# Title\n\n## S", "use '##'"),
        (lesson("", "See [[cite:nope @ p. 1]]."), "unknown source 'nope'"),
        (lesson("", "See [[cite:openstax-chem2e @ ]]."), "empty locator"),
        (lesson("", "See [[cite openstax]]."), "malformed citation"),
        (lesson("", "$$ x = 1"), "unbalanced '$$'"),
        (lesson("```check\ntype: mcq\nprompt: [unclosed\n```"), "YAML doesn't parse"),
        (lesson("```check\n- just\n- a list\n```"), "expected 'key: value'"),
        (
            lesson(
                "```check\ntype: essay\nprompt: p\nanswer: a\nexplanation: e\nobjective: obj-balance-equations\n```"
            ),
            "'type' must be one of",
        ),
        (
            lesson(
                "```check\ntype: mcq\nprompt: p\noptions: [a, b]\nanswer: c\nexplanation: e\n"
                "objective: obj-balance-equations\n```"
            ),
            "not among the options",
        ),
        (
            lesson(
                "```check\ntype: shortAnswer\nprompt: p\nanswer: a\nexplanation: e\nobjective: obj-x\n```"
            ),
            "unknown objective 'obj-x'",
        ),
        (
            lesson(
                "```check\ntype: shortAnswer\nprompt: p\nexplanation: e\nobjective: obj-balance-equations\n```"
            ),
            "missing 'answer'",
        ),
        (lesson("```video\nyoutubeId: short\n```"), "11-character"),
        (lesson("```video\nyoutubeId: 0RRVV4Diomg\nstart: 60\nend: 30\n```"), "'end' must be"),
        (lesson("```callout\nkind: rant\ntext: t\n```"), "'kind' must be one of"),
        (lesson("```exercise\nprompt: p\nhints: nope\nsolution: s\n```"), "'hints' must be a list"),
        (
            lesson("```figure\nurl: https://x.org/a.png\ncaption: c\ncredit: c\nlicense: CC BY\n```"),
            "missing 'alt'",
        ),
        (lesson("```figure\nurl: http://x.org/a.png\nalt: a\ncredit: c\nlicense: CC BY\n```"), "https URL"),
        (
            lesson("```gloss\ntext: Gallia est omnis\ngloss: Gaul is\ntranslation: t\n```"),
            "same number of words",
        ),
        (lesson("```check\ntype: mcq"), "never closed"),
    ],
)
def test_errors(md: str, fragment: str) -> None:
    errors = check(md)
    assert any(fragment in e for e in errors), errors


def test_errors_carry_line_numbers() -> None:
    md = lesson("```callout\nkind: rant\ntext: t\n```")
    assert check(md)[0].startswith("line 7: callout block")


def test_unknown_blocks_and_citations_inside_code_are_ignored() -> None:
    md = lesson("```python\n# [[cite:nope]]\nprint('$$')\n```\n\n```mermaid\ngraph TD\n```")
    assert check(md) == []


def test_valid_blocks() -> None:
    blocks = "\n\n".join(
        [
            "```video\nyoutubeId: 0RRVV4Diomg\nstart: 0\nend: 600\ncaption: The periodic table\n```",
            "```callout\nkind: safety\ntext: Don't mix bleach and ammonia.\n```",
            "```exercise\nprompt: Balance it.\nhints: [Count H, Count O]\nsolution: 2, 1, 2\n```",
            "```gloss\ntext: Gallia est omnis divisa\ngloss: Gaul is all divided\ntranslation: All Gaul is divided\n```",
            "```figure\nurl: https://upload.wikimedia.org/x.png\nalt: A table\ncaption: c\ncredit: c\nlicense: CC BY 4.0\n```",
        ]
    )
    assert check(lesson(blocks)) == []
