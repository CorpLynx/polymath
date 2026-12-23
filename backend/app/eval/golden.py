"""The five golden briefs from the quality bar (docs/spec/24-milestones.md) and what each must show.

`order` pairs say which ideas must come before which: the first lesson that mentions any of the first terms
must come before the first lesson that mentions any of the second (titles and objective texts, lowercase).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.schemas.intake import Brief


@dataclass(frozen=True)
class Golden:
    name: str
    brief: Brief
    craft: bool = False  # photography and poetry: assignments with critique lessons, not only reading
    order: list[tuple[tuple[str, ...], tuple[str, ...]]] = field(default_factory=list)


GOLDEN: list[Golden] = [
    Golden(
        name="intro-chemistry",
        brief=Brief(
            topic="Intro Chemistry",
            scope="Atoms and the periodic table, bonding, the mole, and writing and balancing reactions",
            goal="Understand the basics before my first-year university chemistry course",
            level="beginner",
            daily_minutes=20,
            formats=["read", "watch", "practice"],
        ),
        order=[(("atom",), ("stoichiometr", "limiting reactant"))],
    ),
    Golden(
        name="beginner-latin",
        brief=Brief(
            topic="Beginner Latin",
            scope="Pronunciation, the first and second declensions, present-tense verbs and simple sentences",
            goal="Read simple Latin sentences and short adapted passages from Caesar",
            level="beginner",
            daily_minutes=20,
            formats=["read", "practice"],
        ),
        order=[(("first declension", "nominative"), ("caesar",))],
    ),
    Golden(
        name="quantum-cryptography",
        brief=Brief(
            topic="Quantum Cryptography",
            scope="From the mathematical basics to the BB84 protocol and why it is secure",
            goal="Understand how quantum key distribution works, starting from scratch",
            level="beginner",
            daily_minutes=30,
            formats=["read", "practice", "project"],
        ),
        order=[(("linear algebra", "vector", "matri"), ("bb84",)), (("probabilit",), ("bb84",))],
    ),
    Golden(
        name="photography",
        brief=Brief(
            topic="Photography",
            scope="Exposure, composition, light and basic editing, with any camera or phone",
            goal="Take photos I'm proud of and understand why they work",
            level="beginner",
            daily_minutes=20,
            formats=["watch", "practice", "project"],
        ),
        craft=True,
        order=[(("exposure", "aperture", "shutter"), ("editing", "edit "))],
    ),
    Golden(
        name="writing-poetry",
        brief=Brief(
            topic="Writing Poetry",
            scope="Image, line, sound, meter, fixed forms and revision",
            goal="Write and revise my own poems and read published poems closely",
            level="beginner",
            daily_minutes=20,
            formats=["read", "project"],
        ),
        craft=True,
    ),
]


def by_name(names: list[str] | None) -> list[Golden]:
    if not names:
        return list(GOLDEN)
    known = {g.name: g for g in GOLDEN}
    missing = [n for n in names if n not in known]
    if missing:
        raise SystemExit(f"unknown golden briefs {missing}; choose from {sorted(known)}")
    return [known[n] for n in names]
