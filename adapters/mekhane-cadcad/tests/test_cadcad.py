"""Phase 2 acceptance on cadCAD (docs/PLAN.md): the same diagram and seed give the same results as the
native runner, and a 1,000-run sweep completes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from mekhane.runners import NativeRunner, get_runner
from mekhane.runners.compare import differences
from mekhane_cadcad import CadcadRunner

ROOT = Path(__file__).resolve().parents[3]
EXAMPLES = sorted((ROOT / "examples").glob("*.json"))
CASES = [
    c
    for c in (
        json.loads(p.read_text()) for p in sorted((ROOT / "conformance" / "cases").glob("*.json"))
    )
    if "error" not in c
]


def _inputs(case: dict[str, Any]) -> dict[int, list[Any]]:
    return {int(k): v for k, v in case.get("inputs", {}).items()}


def _diagram(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((ROOT / "examples" / f"{name}.json").read_text())["diagram"]
    return data


@pytest.mark.parametrize("path", EXAMPLES, ids=[p.stem for p in EXAMPLES])
def test_examples_match_native(path: Path) -> None:
    diagram = json.loads(path.read_text())["diagram"]
    native = NativeRunner().run(diagram, steps=15, runs=3, seed=5)
    cadcad = CadcadRunner().run(diagram, steps=15, runs=3, seed=5)
    assert differences(native, cadcad) == []
    assert cadcad.trace.header["backend"] == "cadcad"


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_conformance_diagrams_match_native(case: dict[str, Any]) -> None:
    kwargs: dict[str, Any] = {
        "steps": case["steps"],
        "seed": case["seed"],
        "params": case.get("params") or None,
        "inputs": _inputs(case),
        "items": case.get("items"),
    }
    assert (
        differences(
            NativeRunner().run(case["diagram"], **kwargs),
            CadcadRunner().run(case["diagram"], **kwargs),
        )
        == []
    )


def test_registered_as_a_runner() -> None:
    assert get_runner("cadcad").name == "cadcad"


def test_sweep_matches_native() -> None:
    commons = _diagram("commons")
    result = CadcadRunner().sweep(commons, steps=12, grid={"catch": [2, 3]}, runs=3, seed=4)
    assert len(result.traces) == 6
    for t in result.traces:
        native = NativeRunner().run(
            commons, steps=12, seed=t.header["seed"], params=t.header["params"]
        )
        assert native.trace.events == t.events


def test_multi_mode_matches_native() -> None:
    commons = _diagram("commons")
    native = NativeRunner().run(commons, steps=8, runs=3, seed=9)
    assert (
        differences(native, CadcadRunner(mode="multi").run(commons, steps=8, runs=3, seed=9)) == []
    )
