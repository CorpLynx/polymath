"""Client version gate: `/v1` requests from an app older than MIN_CLIENT_VERSION get 426 client_outdated."""

from __future__ import annotations

import re

_VERSION = re.compile(r"^\d+(\.\d+){0,2}$")


def parse_version(value: str) -> tuple[int, int, int]:
    """'1', '1.2' or '1.2.3' -> (1, 2, 3) padded with zeros. Raises ValueError otherwise."""
    value = value.strip()
    if not _VERSION.match(value):
        raise ValueError(f"not a version: {value!r}")
    parts = [int(p) for p in value.split(".")]
    major, minor, patch = [*parts, 0, 0][:3]
    return major, minor, patch


def is_outdated(client: str, minimum: str) -> bool:
    return parse_version(client) < parse_version(minimum)
