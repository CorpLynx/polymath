"""Denylist: shadow libraries and piracy sites, which share books and papers without the rights holders'
permission.

A site is matched on domain labels, never on substrings, so `openlibgen-foo.example` is fine while
`libgen.rs` and `www.libgen.rs` are not. Two kinds of entries:

- `names`: the site's registrable-domain name under any TLD. `"libgen"` denies `libgen.rs`, `libgen.li` and
  any future `libgen.<tld>`, plus their subdomains, but not `libgen.example.edu` (where `example.edu` is the
  registrable domain).
- `domains`: exact registrable domains (and their subdomains), for mirrors whose name alone is too generic.

To extend the list, add a `DeniedSite` (or a name or domain to an existing one) and a test case.
Sources: the domains named in Wikipedia's articles on Anna's Archive, Library Genesis, Z-Library and Sci-Hub
(checked 2026-12-22), plus widely known ebook piracy sites and torrent indexes.
"""

from __future__ import annotations

from collections.abc import Container
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit


@dataclass(frozen=True)
class DeniedSite:
    name: str
    kind: Literal["shadow library", "piracy site"]
    names: tuple[str, ...] = ()
    domains: tuple[str, ...] = ()


DENIED_SITES: tuple[DeniedSite, ...] = (
    DeniedSite("Anna's Archive", "shadow library", names=("annas-archive",)),
    DeniedSite("Pirate Library Mirror", "shadow library", domains=("pilimi.org",)),
    DeniedSite("Shadow Library Uptime Monitor", "shadow library", domains=("open-slum.org",)),
    DeniedSite(
        "Library Genesis",
        "shadow library",
        names=("libgen", "libgenesis", "library-genesis"),
        domains=("gen.lib.rus.ec", "library.lol", "booksdl.org", "booksdescr.org"),
    ),
    DeniedSite(
        "Z-Library",
        "shadow library",
        # b-ok, 1lib/2lib/3lib, booksc, bookfi and singlelogin are Z-Library's own domains.
        names=(
            "z-lib",
            "z-library",
            "zlibrary",
            "b-ok",
            "1lib",
            "2lib",
            "3lib",
            "booksc",
            "bookfi",
            "singlelogin",
        ),
        domains=("zlibrary-global.se",),
    ),
    DeniedSite(
        "Sci-Hub",
        "shadow library",
        names=("sci-hub", "scihub"),
        domains=("sci-hub.mksa.top", "sci-hub.hkvisa.net", "scihub.wikicn.top", "sci-hub.it.nf"),
    ),
    DeniedSite(
        "Nexus / Standard Template Construct", "shadow library", domains=("standard-template-construct.org",)
    ),
    DeniedSite("PDF Drive", "piracy site", names=("pdfdrive",)),
    DeniedSite("OceanofPDF", "piracy site", names=("oceanofpdf",)),
    DeniedSite(
        "Pirated PDF archives",
        "piracy site",
        domains=(
            "dokumen.pub",
            "ebin.pub",
            "vdoc.pub",
            "epdf.pub",
            "epub.pub",
            "pdfcoffee.com",
            "pdfroom.com",
        ),
    ),
    DeniedSite("FreeBookSpot", "piracy site", names=("freebookspot",)),
    DeniedSite("Ebookee", "piracy site", names=("ebookee",)),
    DeniedSite("Mobilism", "piracy site", names=("mobilism",)),
    DeniedSite("WoWebook", "piracy site", names=("wowebook",)),
    DeniedSite("All IT eBooks", "piracy site", names=("allitebooks",)),
    DeniedSite("The Pirate Bay", "piracy site", names=("thepiratebay", "piratebay")),
    DeniedSite("1337x", "piracy site", names=("1337x",)),
    DeniedSite("AudioBook Bay", "piracy site", names=("audiobookbay",)),
)

# Second-level labels under a two-letter country TLD that are public suffixes themselves (co.uk, com.au...).
# An approximation of the Public Suffix List, good enough to find a registrable name.
_SECOND_LEVEL = frozenset({"co", "com", "net", "org", "ac", "edu", "gov", "or", "ne", "go"})

_BY_NAME = {name: site for site in DENIED_SITES for name in site.names}
_BY_DOMAIN = {domain: site for site in DENIED_SITES for domain in site.domains}


def normalized_host(url: str) -> str | None:
    """Lowercase ASCII host of an http(s) URL, without port or trailing dot; None for anything else."""
    try:
        parts = urlsplit(url.strip())
        host = (parts.hostname or "").rstrip(".")
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not host:
        return None
    try:
        return host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None


def registrable_domain(host: str) -> str:
    """`www.libgen.rs` -> `libgen.rs`, `news.bbc.co.uk` -> `bbc.co.uk` (approximate; see `_SECOND_LEVEL`)."""
    labels = host.lower().rstrip(".").split(".")
    suffix = 2 if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL else 1
    return ".".join(labels[-(suffix + 1) :])


def host_in(host: str, domains: Container[str]) -> str | None:
    """The entry of `domains` that `host` is, or is a subdomain of."""
    labels = host.split(".")
    for i in range(len(labels) - 1):
        candidate = ".".join(labels[i:])
        if candidate in domains:
            return candidate
    return None


def is_denied(url: str) -> str | None:
    """Why `url` must not be used, in plain words, or None if the denylist allows it."""
    try:
        scheme = urlsplit(url.strip()).scheme.lower()
    except ValueError:
        return "The link is not a valid URL."
    if scheme not in ("http", "https"):
        shown = f"{scheme}:" if scheme else "a link without a scheme"
        return f"Only http and https links are allowed, not {shown}."
    host = normalized_host(url)
    if host is None:
        return "The link has no valid host."
    site = None
    if (domain := host_in(host, _BY_DOMAIN)) is not None:
        site = _BY_DOMAIN[domain]
    else:
        site = _BY_NAME.get(registrable_domain(host).split(".")[0])
    if site is None:
        return None
    return f"{site.name} is a {site.kind}: it shares books and papers without the rights holders' permission."
