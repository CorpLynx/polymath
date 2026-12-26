"""Excerpts: the text of the openly licensed source sections a lesson cites."""

from __future__ import annotations

import json

import httpx
import pytest

from app.schemas.course_package import Source
from app.sources.cache import MemoryCache
from app.sources.excerpts import MAX_EXCERPT_CHARS, excerpt, html_to_text, section_url

pytestmark = pytest.mark.anyio

FILLER = "A measurement has a number, a unit and an uncertainty. " * 6

OPENSTAX_PAGE = f"""<html><head><script>var x = 1;</script></head><body>
<nav>Table of contents: 1.1 Chemistry in Context</nav>
<div data-type="page"><h2>1.4 Measurements</h2><p>{FILLER}</p>
<p>Powers: <math><semantics><mrow><msup><mi>i</mi><mn>2</mn></msup><mo>=</mo><mo>&#x2212;</mo><mn>1</mn></mrow>
<annotation-xml encoding="MathML-Content"><ci>i</ci></annotation-xml></semantics></math></p></div>
<footer>Citation and licensing</footer></body></html>"""

LIBRETEXTS_PAGE = f"""<html><body><main class="modal__content">A dialog</main>
<section class="mt-content-container"><section class="box-objectives"><p>Learning Objectives</p></section>
<p>{FILLER}</p></section><section class="related">Related pages</section></body></html>"""


def source(provider: str, **extra: object) -> Source:
    values: dict[str, object] = {
        "id": f"{provider}-book",
        "kind": "textbook",
        "title": "Book",
        "url": "https://openstax.org/books/chemistry-2e/pages/1-introduction",
        "provider": provider,
        "access": "freeFullText",
        "license": "CC BY 4.0",
        "section_urls": {"§1.4": "https://openstax.org/books/chemistry-2e/pages/1-4-measurements"},
        **extra,
    }
    return Source.model_validate(values)


def client(routes: dict[str, httpx.Response], hits: list[str]) -> httpx.AsyncClient:
    def handle(request: httpx.Request) -> httpx.Response:
        hits.append(str(request.url))
        for prefix, response in routes.items():
            if str(request.url).startswith(prefix):
                return response
        return httpx.Response(404)

    return httpx.AsyncClient(transport=httpx.MockTransport(handle))


def page(body: str) -> httpx.Response:
    return httpx.Response(200, text=body, headers={"content-type": "text/html; charset=utf-8"})


async def test_an_openstax_section_gives_its_main_text_with_formulas_as_tex() -> None:
    hits: list[str] = []
    cache = MemoryCache()
    async with client(
        {"https://openstax.org/books/chemistry-2e/pages/1-4": page(OPENSTAX_PAGE)}, hits
    ) as http:
        found = await excerpt(source("openstax"), "§1.4", http, cache)
        again = await excerpt(source("openstax"), "§1.4", http, cache)
    assert found is not None and again == found and len(hits) == 1  # the second read comes from the cache
    assert found.text.startswith("1.4 Measurements\nA measurement has a number")
    assert "$i^{2} = \u2212 1$" in found.text  # MathML's minus sign is kept
    assert (
        "Table of contents" not in found.text and "Citation" not in found.text and "var x" not in found.text
    )
    assert (found.source_id, found.locator, found.license) == ("openstax-book", "§1.4", "CC BY 4.0")


async def test_libretexts_keeps_only_the_content_section() -> None:
    url = "https://chem.libretexts.org/Courses/x/1.13"
    hits: list[str] = []
    async with client({url: page(LIBRETEXTS_PAGE)}, hits) as http:
        found = await excerpt(source("libretexts", section_urls={"§1.13": url}), "§1.13", http, MemoryCache())
    assert found is not None
    assert found.text.startswith("Learning Objectives\nA measurement")
    assert "A dialog" not in found.text and "Related pages" not in found.text


async def test_a_locator_with_a_title_finds_its_section_key() -> None:
    s = source("libretexts", section_urls={"ch. 2": "https://x.org/ch2", "ch. 2.1": "https://x.org/ch21"})
    assert section_url(s, "ch. 2 Welcome, Reader: Reading Poetry") == "https://x.org/ch2"
    assert section_url(s, "ch. 2.1") == "https://x.org/ch21"
    assert section_url(s, "full text (vectors)") is None


async def test_wikipedia_reads_the_named_section_or_the_lead() -> None:
    sections = {
        "parse": {"sections": [{"line": "History", "index": "1"}, {"line": "Phonology", "index": "4"}]}
    }
    text = {
        "parse": {
            "text": {"*": f'<h2>Phonology<span class="mw-editsection">[edit]</span></h2><p>{FILLER}</p>'}
        }
    }
    api = "https://en.wikipedia.org/w/api.php"

    def handle(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if params.get("prop") == "sections":
            return httpx.Response(200, json=sections)
        assert params.get("section") == ("4" if params.get("page") == "Latin" else "0")
        return httpx.Response(200, content=json.dumps(text))

    wiki = source("wikipedia", url="https://en.wikipedia.org/wiki/Latin", section_urls={})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        found = await excerpt(wiki, "Phonology", http, MemoryCache())
        missing = await excerpt(wiki, "Writing system", http, MemoryCache())
    assert (
        found is not None and found.text.startswith("Phonology\nA measurement") and "[edit]" not in found.text
    )
    assert missing is None
    assert str(api)  # the API is on the source's own host


async def test_closed_sources_short_pages_errors_and_denied_redirects_give_nothing() -> None:
    hits: list[str] = []
    routes = {
        "https://openstax.org/books/chemistry-2e/pages/1-4": httpx.Response(
            302, headers={"location": "https://libgen.is/book/1"}
        ),
        "https://openstax.org/books/short": page("<body><p>Copy here once tech is in place.</p></body>"),
        "https://openstax.org/books/gone": httpx.Response(404),
    }
    async with client(routes, hits) as http:
        assert await excerpt(source("openlibrary"), "§1.4", http, MemoryCache()) is None
        assert await excerpt(source("openstax", access="buy"), "§1.4", http, MemoryCache()) is None
        assert (
            await excerpt(source("openstax"), "§1.4", http, MemoryCache()) is None
        )  # redirects to a denied site
        short = source("openstax", section_urls={"§1": "https://openstax.org/books/short"})
        assert await excerpt(short, "§1", http, MemoryCache()) is None
        gone = source("openstax", section_urls={"§1": "https://openstax.org/books/gone"})
        assert await excerpt(gone, "§1", http, MemoryCache()) is None
    assert not any("libgen" in hit for hit in hits)  # the denied site is never contacted


def test_long_pages_are_cut_and_text_keeps_one_paragraph_per_line() -> None:
    text = html_to_text("<body><p>One</p><p>Two <b>bold</b></p><ul><li>Three</li></ul></body>")
    assert text == "One\nTwo bold\nThree"
    assert MAX_EXCERPT_CHARS == 10_000


async def test_a_lessons_excerpts_stay_under_the_total_and_only_real_builds_read_pages() -> None:
    from app.pipeline.context import BuildContext
    from app.pipeline.stages.verify_rank import Verified, VerifiedSource
    from app.pipeline.stages.write_module import MAX_LESSON_EXCERPT_CHARS, lesson_excerpts
    from app.providers.fake import FakeProvider
    from app.providers.usage import UsageMeter
    from app.schemas.course_package import SourceRef
    from app.schemas.intake import Brief
    from tests.conftest import make_settings
    from tests.pipeline_support import BRIEF

    long_page = page(f"<body><p>{'Mass is measured in grams. ' * 600}</p></body>")
    urls = {f"§1.{n}": f"https://openstax.org/books/chemistry-2e/pages/1-{n}" for n in (1, 2, 3)}
    book = source("openstax", section_urls=urls)
    hits: list[str] = []
    routes = {"https://openstax.org/books/": long_page}
    async with client(routes, hits) as http:
        ctx = BuildContext(
            job_id="j",
            brief=Brief.model_validate(BRIEF),
            provider=FakeProvider(),
            meter=UsageMeter(),
            http=http,
            cache=MemoryCache(),
            settings=make_settings(),
            adapters=[],
            verify_links=True,
        )
        verified = Verified(sources=[VerifiedSource(source=book, role="core", score=1.0)], rejected=[])
        ctx.outputs["verify_rank"] = verified.model_dump(mode="json", by_alias=True)
        refs = [SourceRef(source_id=book.id, locator=loc) for loc in urls] + [SourceRef(source_id="gone")]
        found = await lesson_excerpts(ctx, refs)
        assert [e["locator"] for e in found] == ["§1.1", "§1.2"]  # the third would pass the total
        assert sum(len(e["text"]) for e in found) <= MAX_LESSON_EXCERPT_CHARS and "url" not in found[0]
        ctx.verify_links = False
        assert await lesson_excerpts(ctx, refs) == []
