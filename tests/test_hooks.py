"""Applying a source to a diagram (mekhane.hooks)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from mekhane.hooks import apply_source
from mekhane.schema import DiagramError

DIAGRAM: dict[str, Any] = {
    "schema_version": "0.1",
    "id": "d",
    "params": {"rate": 1},
    "nodes": [
        {"id": "s", "kind": "source", "activation": "automatic"},
        {"id": "p", "kind": "pool", "initial": {"_": 1}, "max": 10},
    ],
    "connections": [{"id": "f", "kind": "resource", "from": "s", "to": "p", "rate": "$rate"}],
}


class Fixed:
    name = "fixed"

    def __init__(self, amounts: Mapping[str, Mapping[str, int]], params: Mapping[str, int]) -> None:
        self._amounts = amounts
        self._params = params

    def initial_amounts(self) -> Mapping[str, Mapping[str, int]]:
        return self._amounts

    def params(self) -> Mapping[str, int]:
        return self._params


def test_source_sets_initials_and_params() -> None:
    d = apply_source(DIAGRAM, Fixed({"p": {"_": 4, "w": 2}}, {"rate": 3}))
    pool = d.nodes[1]
    assert pool.initial == {"_": 4, "w": 2}  # type: ignore[union-attr]
    assert d.params == {"rate": 3}


def test_source_cannot_name_unknown_pools_or_params() -> None:
    with pytest.raises(DiagramError):
        apply_source(DIAGRAM, Fixed({"q": {"_": 1}}, {}))
    with pytest.raises(DiagramError):
        apply_source(DIAGRAM, Fixed({}, {"speed": 1}))


def test_source_cannot_exceed_max() -> None:
    with pytest.raises(DiagramError):
        apply_source(DIAGRAM, Fixed({"p": {"_": 11}}, {}))
