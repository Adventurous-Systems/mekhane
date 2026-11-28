"""Consent wording for session logs (docs/ethics/session-logging.md).

Two purposes, each with its own wording:

- ``internal``: sessions run to test models and the tool, with the team and its partners. In use now.
- ``research``: sessions whose results may be published. The full ethics process is bolted on before
  it is used: the service offers this wording only when research mode is switched on, and a recording
  made under it needs an ethics approval reference.

Each wording is a JSON file here, ``<purpose>-v<n>.json``, identified by its fingerprint: the SHA-256 of
its canonical JSON, which every consent event stores. A wording that has been used is never edited;
new wording is a new file, so older recordings still verify.
"""

from __future__ import annotations

import json
from functools import cache
from importlib.resources import files
from typing import Any, Literal

from mekhane.trace.canonical import canonical_json, sha256_hex

Purpose = Literal["internal", "research"]
PURPOSES: tuple[Purpose, ...] = ("internal", "research")
CURRENT: dict[Purpose, int] = {"internal": 1, "research": 1}


def consent_text(purpose: Purpose = "internal", version: int | None = None) -> dict[str, Any]:
    """The consent wording for one purpose and version (the current one by default), as data."""
    n = CURRENT[purpose] if version is None else version
    data: dict[str, Any] = json.loads(
        files("mekhane.ethics").joinpath(f"{purpose}-v{n}.json").read_text(encoding="utf-8")
    )
    return data


def text_hash(text: dict[str, Any]) -> str:
    return sha256_hex(canonical_json(text).encode("utf-8"))


@cache
def known_versions() -> dict[str, tuple[Purpose, int]]:
    """Fingerprint to purpose and version, for every wording shipped with this package."""
    out: dict[str, tuple[Purpose, int]] = {}
    for entry in sorted(files("mekhane.ethics").iterdir(), key=lambda e: e.name):
        for purpose in PURPOSES:
            prefix = f"{purpose}-v"
            if entry.name.startswith(prefix) and entry.name.endswith(".json"):
                version = int(entry.name.removeprefix(prefix).removesuffix(".json"))
                out[text_hash(consent_text(purpose, version))] = (purpose, version)
    return out
