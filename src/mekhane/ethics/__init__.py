"""Consent wording for workshop session logs (docs/ethics/session-logging.md).

Each version of the wording is a JSON file in this package. A version is identified by its fingerprint,
the SHA-256 of its canonical JSON, which every consent event stores. Versions are never edited once
used: new wording is a new file, so older recordings still verify.
"""

from __future__ import annotations

import json
from functools import cache
from importlib.resources import files
from typing import Any

from mekhane.trace.canonical import canonical_json, sha256_hex

CURRENT_VERSION = 1


def consent_text(version: int = CURRENT_VERSION) -> dict[str, Any]:
    """The consent wording of one version, as data."""
    data: dict[str, Any] = json.loads(
        files("mekhane.ethics").joinpath(f"consent-v{version}.json").read_text(encoding="utf-8")
    )
    return data


def text_hash(text: dict[str, Any]) -> str:
    return sha256_hex(canonical_json(text).encode("utf-8"))


@cache
def known_versions() -> dict[str, int]:
    """Fingerprint to version number, for every wording shipped with this package."""
    out: dict[str, int] = {}
    for entry in sorted(files("mekhane.ethics").iterdir(), key=lambda e: e.name):
        name = entry.name
        if name.startswith("consent-v") and name.endswith(".json"):
            version = int(name.removeprefix("consent-v").removesuffix(".json"))
            out[text_hash(consent_text(version))] = version
    return out
