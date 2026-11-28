"""Canonical JSON and hashing (semantics section 10)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from mekhane.schema.diagram import Diagram


def _reject_floats(value: Any, where: str = "value") -> None:
    if isinstance(value, float):
        raise TypeError(f"floats are not allowed in state or trace ({where})")
    if isinstance(value, dict):
        for k, v in value.items():
            _reject_floats(v, f"{where}.{k}")
    elif isinstance(value, list | tuple):
        for i, v in enumerate(value):
            _reject_floats(v, f"{where}[{i}]")


def canonical_json(value: Any) -> str:
    """Keys sorted, separators ',' and ':', UTF-8 text, no newline. Floats are refused."""
    _reject_floats(value)
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_diagram(diagram: Diagram) -> dict[str, Any]:
    """The validated diagram with defaults filled in, nodes and connections sorted by id (Q15)."""
    # SEMANTICS-OPEN: Q15
    data = diagram.to_json()
    data["nodes"] = sorted(data["nodes"], key=lambda n: n["id"])
    data["connections"] = sorted(data["connections"], key=lambda c: c["id"])
    return data


def diagram_hash(diagram: Diagram) -> str:
    return sha256_hex(canonical_json(canonical_diagram(diagram)).encode("utf-8"))
