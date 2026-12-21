"""The compact form of a trace that recordings carry (mekhane.trace.compact; the D18 study, option B).

Every trace the engine writes must survive a round trip byte for byte: every conformance case that
runs, every example, and the D18 study's models, whose gates fill one pool through several
connections in a step.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from mekhane.recording import make_recording, verify_recording
from mekhane.runners import NativeRunner
from mekhane.trace.canonical import sha256_hex
from mekhane.trace.compact import CompactError, compact_trace, expand_trace, node_kinds

ROOT = Path(__file__).resolve().parents[1]
CASES = [
    c
    for c in (
        json.loads(p.read_text()) for p in sorted((ROOT / "conformance" / "cases").glob("*.json"))
    )
    if "error" not in c and "diagram" in c and "steps" in c
]
EXAMPLES = sorted((ROOT / "examples").glob("*.json"))


def _workloads() -> Any:
    path = ROOT / "studies" / "d18" / "workloads.py"
    spec = importlib.util.spec_from_file_location("d18_workloads_compact", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _round_trip(diagram: dict[str, Any], trace: str) -> str:
    kinds = node_kinds(diagram)
    compact = compact_trace(trace, kinds)
    assert expand_trace(compact, kinds) == trace
    assert expand_trace(trace, kinds) == trace  # a full trace is left alone
    return compact


def _run(diagram: dict[str, Any], steps: int, seed: int, **kw: Any) -> str:
    return NativeRunner().run(diagram, steps=steps, seed=seed, **kw).trace.to_jsonl()


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_every_conformance_case_round_trips(case: dict[str, Any]) -> None:
    inputs = {int(k): v for k, v in case.get("inputs", {}).items()}
    trace = _run(
        case["diagram"],
        case["steps"],
        case.get("seed", 0),
        params=case.get("params") or None,
        inputs=inputs,
        items=case.get("items"),
    )
    _round_trip(case["diagram"], trace)


@pytest.mark.parametrize("path", EXAMPLES, ids=[p.stem for p in EXAMPLES])
def test_every_example_round_trips(path: Path) -> None:
    diagram = json.loads(path.read_text())["diagram"]
    _round_trip(diagram, _run(diagram, 40, 7))


def test_a_trace_without_items_is_unchanged() -> None:
    diagram = json.loads((ROOT / "examples" / "commons.json").read_text())["diagram"]
    trace = _run(diagram, 10, 0)
    assert compact_trace(trace, node_kinds(diagram)) == trace


@pytest.mark.parametrize("name", ["disassembly", "logistics", "stock", "tokenise", "exchange"])
def test_study_models_round_trip_and_shrink(name: str) -> None:
    diagram = getattr(_workloads(), name)(300, "ifc")
    trace = _run(diagram, 60, 7)
    compact = _round_trip(diagram, trace)
    if name != "exchange":  # where everything moves every step, nothing can be saved (finding 5)
        assert len(compact) < len(trace) / 2


def test_a_recording_stores_the_compact_form_and_verifies() -> None:
    diagram = _workloads().disassembly(200, "ifc")
    rec = make_recording(diagram, steps=30, seed=7)
    full = _run(diagram, 30, 7)
    assert rec.version == 2
    assert rec.trace == compact_trace(full, node_kinds(diagram)) and rec.trace != full
    assert rec.trace_hash == sha256_hex(full.encode("utf-8")) and rec.full_trace() == full
    assert verify_recording(rec.to_json()).ok


def test_a_version_1_recording_still_verifies() -> None:
    diagram = _workloads().disassembly(50, "short")
    rec = make_recording(diagram, steps=10, seed=7).to_json()
    rec["version"] = 1
    rec["trace"] = _run(diagram, 10, 7)
    assert verify_recording(rec).ok


def test_a_tampered_arrival_fails_verification() -> None:
    diagram = _workloads().disassembly(50, "short")
    rec = make_recording(diagram, steps=10, seed=7).to_json()
    lines = rec["trace"].splitlines(keepends=True)
    at = next(i for i, line in enumerate(lines) if '"arrived"' in line)
    event = json.loads(lines[at])
    pool, row = next(iter(event["arrived"].items()))
    rtype, ids = next(iter(row.items()))
    if len(ids) < 2:
        pytest.skip("needs a step with two arrivals")
    event["arrived"][pool][rtype] = list(reversed(ids))
    lines[at] = json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n"
    rec["trace"] = "".join(lines)
    result = verify_recording(rec)
    assert not result.ok and result.stored_trace_hash != result.trace_hash


def test_arrivals_without_initial_positions_are_refused() -> None:
    text = '{"kind":"header"}\n{"arrived":{"p":{"b":["x"]}},"kind":"state","step":0}\n'
    with pytest.raises(CompactError):
        expand_trace(text, {"p": "pool"})
