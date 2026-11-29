"""The D18 study (studies/d18) as tests: what each way of listing item positions can rebuild.

Differential: for every item conformance case and for the study's models, a replay of the trace with
no engine is compared with the engine's own state after every step.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from mekhane.runners import NativeRunner
from mekhane.semantics import compile_diagram

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "studies" / "d18"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"d18_{name}", STUDY / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


P = _load("positions")
W = _load("workloads")

CASES = [
    c
    for c in (
        json.loads(p.read_text())
        for p in sorted((ROOT / "conformance" / "cases").glob("item-*.json"))
    )
    if "error" not in c
    and c["diagram"]["schema_version"] == "0.2"
    and c.get("items", c["diagram"].get("items", "tracked")) == "tracked"
]


def _truth(
    diagram: Any, steps: int, seed: int, params: Any = None, inputs: Any = None
) -> list[Any]:
    out = []
    for r in NativeRunner().stepper(diagram, seed=seed, params=params, inputs=inputs):
        if r.step >= steps:
            break
        held = {p: {t: list(ids) for t, ids in row.items()} for p, row in r.state.held.items()}
        queued = {d: [i for e in q if len(e) == 3 for i in e[2]] for d, q in r.state.delays.items()}
        out.append((r.step, P.normalise(held, queued)))
    return out


def _fidelity(
    diagram: Any, encoding: str, steps: int, seed: int = 7, params: Any = None, inputs: Any = None
) -> Any:
    kinds = {n.id: n.kind for n in compile_diagram(diagram, params).diagram.nodes}
    trace = NativeRunner().run(diagram, steps=steps, seed=seed, params=params, inputs=inputs).trace
    encoded = P.encode(trace.events, encoding, kinds)
    return P.compare(
        _truth(diagram, steps, seed, params, inputs), P.replay(encoded, encoding, kinds)
    )


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
@pytest.mark.parametrize("encoding", ["every", "changes", "changes-30"])
def test_lossless_encodings_rebuild_every_case(case: dict[str, Any], encoding: str) -> None:
    inputs = {int(k): v for k, v in case.get("inputs", {}).items()}
    fidelity = _fidelity(
        case["diagram"], encoding, case["steps"], case["seed"], case.get("params") or None, inputs
    )
    assert fidelity.exact, fidelity


@pytest.mark.parametrize("workload", sorted(W.WORKLOADS))
@pytest.mark.parametrize("encoding", ["every", "changes", "changes-30"])
def test_lossless_encodings_rebuild_every_model(workload: str, encoding: str) -> None:
    assert _fidelity(W.WORKLOADS[workload](120, "ifc"), encoding, steps=80).exact


def test_the_drafted_d18_misorders_a_pool_that_a_gate_fills_through_several_connections() -> None:
    """The draft said a replay needs only the initial state and the flows. A gate that deals several
    items to one pool through different connections in one step breaks that: each flow event lists its
    own items, so their interleaving is lost. Every item is still in the right place."""
    fidelity = _fidelity(W.disassembly(120, "short"), "initial", steps=40)
    assert fidelity.wrong_order > 0 and fidelity.wrong_place == 0
    assert fidelity.first_wrong == 0
    # A checkpoint only puts it right at the checkpoint.
    assert _fidelity(W.disassembly(120, "short"), "checkpoint-30", steps=40).wrong_order > 0


@pytest.mark.parametrize("workload", ["logistics", "stock", "tokenise", "exchange"])
def test_the_drafted_d18_is_exact_where_no_pool_is_filled_by_interleaved_flows(
    workload: str,
) -> None:
    assert _fidelity(W.WORKLOADS[workload](120, "short"), "initial", steps=80).exact


def test_the_lean_encodings_are_smaller_and_changes_lists_only_arrivals() -> None:
    diagram = W.stock(300, "ifc")
    kinds = {n.id: n.kind for n in compile_diagram(diagram).diagram.nodes}
    events = NativeRunner().run(diagram, steps=50).trace.events
    size = {e: len(json.dumps(P.encode(events, e, kinds))) for e in P.ENCODINGS}
    # Every encoding carries the initial state, with all 300 records; after it, 50 steps of one move each.
    assert size["every"] > 5 * size["changes"]
    assert size["changes"] < size["checkpoint-30"] < size["every"]
    states = [
        e for e in P.encode(events, "changes", kinds) if e["kind"] == "state" and e["step"] >= 0
    ]
    # One item is issued a step, so each state lists exactly that one arrival.
    assert all(len(s["arrived"]["site"]["beam"]) == 1 for s in states)
    assert not any("held" in s for s in states)


def test_seek_reads_only_from_the_last_full_listing() -> None:
    diagram = W.stock(100, "short")
    kinds = {n.id: n.kind for n in compile_diagram(diagram).diagram.nodes}
    events = NativeRunner().run(diagram, steps=70).trace.events
    truth = dict(_truth(diagram, 70, 0))
    for name, worst in (("every", 0), ("changes", 70), ("changes-30", 29)):
        encoded = P.encode(events, name, kinds)
        assert max(r for _, r in P.reads_per_step(encoded)) == worst
        positions, read = P.seek(encoded, name, kinds, 58)
        assert positions == truth[58]
        assert read == {"every": 0, "changes": 59, "changes-30": 29}[name]
