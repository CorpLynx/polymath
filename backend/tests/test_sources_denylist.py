"""Denylist: shadow libraries and piracy sites are rejected by domain label, lookalikes are not."""

from __future__ import annotations

import pytest

from app.sources.denylist import DENIED_SITES, is_denied, registrable_domain


@pytest.mark.parametrize(
    "url",
    [
        "https://annas-archive.org/md5/0123456789abcdef",
        "https://www.annas-archive.li/search?q=chemistry",
        "https://annas-archive.gl/",
        "http://libgen.rs/book/index.php?md5=1",
        "https://libgen.is/",
        "https://LIBGEN.LC/ads.php",
        "https://libgen.li:443/file.php?id=1",
        "https://libgen.rs./",
        "https://download.library.lol/main/1",
        "http://gen.lib.rus.ec/",
        "https://z-lib.org/",
        "https://z-lib.is/book/1",
        "https://zh.z-library.se/",
        "https://singlelogin.re/",
        "https://b-ok.cc/book/1",
        "https://1lib.domains/",
        "https://booksc.org/",
        "https://sci-hub.se/10.1000/xyz123",
        "https://sci-hub.ru/",
        "https://www.sci-hub.st/",
        "https://user:password@sci-hub.box/",
        "https://sci-hub.mksa.top/10.1000/xyz",
        "https://www.pdfdrive.com/chemistry-books.html",
        "https://oceanofpdf.com/authors/x/",
        "https://dokumen.pub/chemistry-2e.html",
        "https://thepiratebay.org/search.php?q=textbook",
    ],
)
def test_shadow_libraries_are_denied(url: str) -> None:
    reason = is_denied(url)
    assert reason is not None
    assert "without the rights holders' permission" in reason


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/book.pdf",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "magnet:?xt=urn:btih:abc",
        "data:text/html,hello",
        "mailto:someone@example.com",
        "//example.com/no-scheme",
        "openstax.org/details/books/chemistry-2e",
    ],
)
def test_only_http_and_https_are_allowed(url: str) -> None:
    reason = is_denied(url)
    assert reason is not None and "http and https" in reason


def test_urls_without_a_host_are_denied() -> None:
    assert is_denied("https:///path") is not None
    assert is_denied("http://[::1") is not None  # unparseable


@pytest.mark.parametrize(
    "url",
    [
        "https://openlibgen-foo.example/",
        "https://libgenesis-study.org/",
        "https://notsci-hub.com/",
        "https://sci-hub-news.example.com/",
        "https://scihub.copernicus.eu/dhus/",  # ESA's Copernicus Open Access Hub: a subdomain, not the site
        "https://libgen.example.edu/catalog",
        "https://zlib.net/",  # the compression library
        "https://www.z-library-review.com/",
        "https://pdfdrive.example.org/",
        "https://en.wikipedia.org/wiki/Library_Genesis",
        "https://openstax.org/details/books/chemistry-2e",
        "https://archive.org/details/generalchemistry00paul",
        "https://openlibrary.org/works/OL477706W",
        "https://www.bbc.co.uk/news",
        "http://localhost:8000/health",
    ],
)
def test_lookalikes_and_legitimate_sites_are_allowed(url: str) -> None:
    assert is_denied(url) is None


def test_every_listed_site_is_denied() -> None:
    """New entries are covered automatically: any TLD for names, the domain and its subdomains for domains."""
    for site in DENIED_SITES:
        for name in site.names:
            for tld in ("org", "se", "co.uk", "xyz"):
                assert is_denied(f"https://{name}.{tld}/") is not None, (name, tld)
                assert is_denied(f"https://mirror.{name}.{tld}/x") is not None, (name, tld)
        for domain in site.domains:
            assert is_denied(f"https://{domain}/") is not None, domain
            assert is_denied(f"https://www.{domain}/x") is not None, domain
            assert is_denied(f"https://{domain}.example.com/") is None, domain


def test_registrable_domain() -> None:
    assert registrable_domain("www.libgen.rs") == "libgen.rs"
    assert registrable_domain("news.bbc.co.uk") == "bbc.co.uk"
    assert registrable_domain("a.b.example.com") == "example.com"
    assert registrable_domain("localhost") == "localhost"
