# Locators use en dashes, as in sourceRefs and citations.
# ruff: noqa: RUF001
"""Fixed, openly licensed sources for mock builds: no network, the same answer for any query.

They come from the sample course (Intro Chemistry). A mock build of any topic uses them, which is fine for UI
work and the offline eval smoke run; their links are real, but mock builds don't fetch them.
"""

from __future__ import annotations

import httpx

from app.sources.base import Cache, SectionLink, SourceCandidate, SourceQuery

CHEM2E = "https://openstax.org/books/chemistry-2e/pages/"

FIXED_SOURCES: tuple[SourceCandidate, ...] = (
    SourceCandidate(
        id="openstax:chemistry-2e",
        adapter="fixed",
        provider="openstax",
        kind="textbook",
        title="Chemistry 2e",
        authors=["Paul Flowers", "Klaus Theopold", "Richard Langley", "William R. Robinson"],
        url="https://openstax.org/details/books/chemistry-2e",
        access="freeFullText",
        license="CC BY-NC-SA 4.0",
        description="A peer-reviewed introductory chemistry textbook from OpenStax.",
        year=2019,
        sections=[
            SectionLink(
                locator="§1.2",
                title="Phases and Classification of Matter",
                url=CHEM2E + "1-2-phases-and-classification-of-matter",
            ),
            SectionLink(
                locator="§2.1",
                title="Early Ideas in Atomic Theory",
                url=CHEM2E + "2-1-early-ideas-in-atomic-theory",
            ),
            SectionLink(
                locator="§2.3",
                title="Atomic Structure and Symbolism",
                url=CHEM2E + "2-3-atomic-structure-and-symbolism",
            ),
            SectionLink(locator="§2.5", title="The Periodic Table", url=CHEM2E + "2-5-the-periodic-table"),
            SectionLink(
                locator="§3.1",
                title="Formula Mass and the Mole Concept",
                url=CHEM2E + "3-1-formula-mass-and-the-mole-concept",
            ),
            SectionLink(
                locator="§4.1",
                title="Writing and Balancing Chemical Equations",
                url=CHEM2E + "4-1-writing-and-balancing-chemical-equations",
            ),
            SectionLink(
                locator="§4.3", title="Reaction Stoichiometry", url=CHEM2E + "4-3-reaction-stoichiometry"
            ),
            SectionLink(locator="§4.4", title="Reaction Yields", url=CHEM2E + "4-4-reaction-yields"),
        ],
    ),
    SourceCandidate(
        id="phet:build-an-atom",
        adapter="fixed",
        provider="phet",
        kind="simulation",
        title="Build an Atom",
        authors=["PhET Interactive Simulations, University of Colorado Boulder"],
        url="https://phet.colorado.edu/en/simulations/build-an-atom",
        access="freeFullText",
        license="CC BY 4.0",
        description="An interactive simulation for building atoms from protons, neutrons and electrons.",
    ),
    SourceCandidate(
        id="youtube:FSyAehMdpyI",
        adapter="fixed",
        provider="youtube",
        kind="video",
        title="The Nucleus: Crash Course Chemistry #1",
        authors=["CrashCourse"],
        url="https://www.youtube.com/watch?v=FSyAehMdpyI",
        access="freeFullText",
        license="Standard YouTube License (embedded, not stored)",
        description="A ten-minute introduction to atoms and the nucleus.",
        sections=[SectionLink(locator="0:00–10:11")],
        duration_seconds=611,
        embeddable=True,
        has_captions=True,
        channel="CrashCourse",
    ),
    SourceCandidate(
        id="wikipedia:Chemistry",
        adapter="fixed",
        provider="wikipedia",
        kind="article",
        title="Chemistry",
        url="https://en.wikipedia.org/wiki/Chemistry",
        access="freeFullText",
        license="CC BY-SA 4.0",
        description="Wikipedia's overview article, for orientation and definitions.",
    ),
)


class FixedSourcesAdapter:
    name = "fixed"

    async def search(
        self, query: SourceQuery, http: httpx.AsyncClient, cache: Cache
    ) -> list[SourceCandidate]:
        return [c.model_copy(deep=True) for c in FIXED_SOURCES]
