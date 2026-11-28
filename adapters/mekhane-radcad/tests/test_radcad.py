"""Phase 2 acceptance on radCAD (docs/PLAN.md): the same diagram and seed give the same results as the
native runner, and a 1,000-run sweep completes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from mekhane.runners import NativeRunner, get_runner
from mekhane.runners.compare import differences
from mekhane_radcad import RadcadRunner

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
    radcad = RadcadRunner().run(diagram, steps=15, runs=3, seed=5)
    assert differences(native, radcad) == []
    assert radcad.trace.header["backend"] == "radcad"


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
            RadcadRunner().run(case["diagram"], **kwargs),
        )
        == []
    )


def test_stepper_matches_native() -> None:
    commons = _diagram("commons")
    native = list(NativeRunner().stepper(commons, seed=2, params={"catch": 3}))
    radcad = list(RadcadRunner().stepper(commons, seed=2, params={"catch": 3}))
    assert [(r.step, r.events, r.state) for r in native] == [
        (r.step, r.events, r.state) for r in radcad
    ]


def test_registered_as_a_runner() -> None:
    assert get_runner("radcad").name == "radcad"


def test_a_parallel_backend_matches_native() -> None:
    commons = _diagram("commons")
    native = NativeRunner().run(commons, steps=10, runs=4, seed=1)
    pathos = RadcadRunner(backend="PATHOS", processes=2).run(commons, steps=10, runs=4, seed=1)
    assert differences(native, pathos) == []


def test_thousand_run_sweep_completes() -> None:
    """Phase 2 acceptance: a 1,000-run sweep through radCAD. 5 catch values x 200 seeds."""
    commons = _diagram("commons")
    result = RadcadRunner(backend="PATHOS").sweep(
        commons, steps=20, grid={"catch": [1, 2, 3, 4, 5]}, runs=200, seed=0
    )
    assert len(result.traces) == 1000
    assert {t.header["params"]["catch"] for t in result.traces} == {1, 2, 3, 4, 5}
    # By hand (examples/commons.json): at a catch of 2 the stock holds at 20 for every seed.
    held = [t for t in result.traces if t.header["params"]["catch"] == 2]
    assert all(
        t.final_state is not None and t.final_state.amounts["fish"] == {"_": 20} for t in held
    )
    # Spot-check equivalence on a sample of the sweep against the native runner.
    for t in result.traces[::97]:
        native = NativeRunner().run(
            commons, steps=20, seed=t.header["seed"], params=t.header["params"]
        )
        assert native.trace.events == t.events
