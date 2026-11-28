"""The cadCAD-convention compiler, run by a minimal executor that follows radCAD's loop.

This checks the compiled blocks without radCAD or cadCAD installed; the adapters' own tests run the
same diagrams on the real libraries.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from mekhane.runners import NativeRunner
from mekhane.runners.blocks import BlockModel, compile_blocks, rebuild_result
from mekhane.runners.compare import differences

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = sorted((ROOT / "examples").glob("*.json"))
CASES = [
    c
    for c in (
        json.loads(p.read_text()) for p in sorted((ROOT / "conformance" / "cases").glob("*.json"))
    )
    if "error" not in c
]


def run_locally(model: BlockModel, steps: int) -> list[dict[str, Any]]:
    """Policies see the previous state; every state update sees it and the summed signal."""
    rows: list[dict[str, Any]] = []
    for run in model.runs:
        state = {**copy.deepcopy(run.initial_state), "simulation": run.index, "subset": 0, "run": 1}
        state.update(substep=0, timestep=0)
        rows.append(copy.deepcopy(state))
        for t in range(1, steps + 1):
            for block in model.state_update_blocks:
                signal: dict[str, Any] = {}
                for policy in block["policies"].values():
                    signal.update(policy(run.system_params, 1, rows, copy.deepcopy(state)))
                new = dict(state)
                for update in block["variables"].values():
                    key, value = update(run.system_params, 1, rows, copy.deepcopy(state), signal)
                    new[key] = value
                new.update(substep=1, timestep=t)
                state = new
                rows.append(copy.deepcopy(state))
    return rows


def _inputs(case: dict[str, Any]) -> dict[int, list[Any]]:
    return {int(k): v for k, v in case.get("inputs", {}).items()}


@pytest.mark.parametrize("path", EXAMPLES, ids=[p.stem for p in EXAMPLES])
def test_examples_match_native(path: Path) -> None:
    diagram = json.loads(path.read_text())["diagram"]
    native = NativeRunner().run(diagram, steps=12, runs=2, seed=3)
    model = compile_blocks(diagram, runs=2, seed=3)
    blocks = rebuild_result(model, run_locally(model, 12), backend="local")
    assert differences(native, blocks) == []


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_conformance_diagrams_match_native(case: dict[str, Any]) -> None:
    params = case.get("params") or None
    items = case.get("items")
    native = NativeRunner().run(
        case["diagram"],
        steps=case["steps"],
        seed=case["seed"],
        params=params,
        inputs=_inputs(case),
        items=items,
    )
    model = compile_blocks(
        case["diagram"], seed=case["seed"], params=params, inputs=_inputs(case), items=items
    )
    blocks = rebuild_result(model, run_locally(model, case["steps"]), backend="local")
    assert differences(native, blocks) == []


def test_grid_sweep_runs_every_combination_with_shared_seeds() -> None:
    commons = json.loads((ROOT / "examples" / "commons.json").read_text())["diagram"]
    model = compile_blocks(commons, runs=2, seed=10, grid={"catch": [2, 3]})
    assert [(r.params["catch"], r.seed) for r in model.runs] == [(2, 10), (2, 11), (3, 10), (3, 11)]
    blocks = rebuild_result(model, run_locally(model, 8), backend="local")
    for catch in (2, 3):
        native = NativeRunner().run(commons, steps=8, runs=2, seed=10, params={"catch": catch})
        chosen = [t for t in blocks.traces if t.header["params"]["catch"] == catch]
        assert differences(native, type(native)(chosen)) == []


def test_halt_on_violation_matches_native() -> None:
    commons = json.loads((ROOT / "examples" / "commons.json").read_text())["diagram"]
    native = NativeRunner().run(commons, steps=10, params={"catch": 3}, halt_on_violation=True)
    model = compile_blocks(commons, params={"catch": 3}, halt_on_violation=True)
    blocks = rebuild_result(model, run_locally(model, 10), backend="local")
    assert differences(native, blocks) == []
    assert native.trace.steps_run < 10
