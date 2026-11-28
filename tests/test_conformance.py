"""Runs every conformance case in conformance/cases/ (format: conformance/README.md)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from mekhane.runners import NativeRunner
from mekhane.schema import DiagramError
from mekhane.semantics import InputError, compile_diagram

ROOT = Path(__file__).resolve().parents[1]
CASES = sorted((ROOT / "conformance" / "cases").glob("*.json"))


def _load(path: Path) -> dict[str, Any]:
    case: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return case


def _inputs(case: Mapping[str, Any]) -> dict[int, list[Any]]:
    return {int(k): list(v) for k, v in case.get("inputs", {}).items()}


def _run(case: Mapping[str, Any], diagram: Any = None, seed: int | None = None) -> Any:
    return (
        NativeRunner()
        .run(
            case["diagram"] if diagram is None else diagram,
            steps=case["steps"],
            seed=case["seed"] if seed is None else seed,
            params=case.get("params") or None,
            inputs=_inputs(case),
        )
        .trace
    )


def _matches(expected: Any, actual: Any) -> bool:
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            k in actual and _matches(v, actual[k]) for k, v in expected.items()
        )
    return bool(expected == actual) and type(expected) is type(actual)


def _states(trace: Any) -> dict[int, dict[str, Any]]:
    return {e["step"]: e for e in trace.events if e["kind"] == "state"}


def _check_amounts(case: Mapping[str, Any], trace: Any) -> None:
    states = _states(trace)
    for step_text, pools in case["expect"].get("amounts", {}).items():
        step = int(step_text)
        assert step in states, f"no state event for step {step}"
        held = states[step]["amounts"]
        for pool, want in pools.items():
            got = held[pool]
            if isinstance(want, int):
                assert sum(got.values()) == want, f"step {step}: {pool} total {got} != {want}"
            else:
                want_nz = {t: a for t, a in want.items() if a != 0}
                assert got == want_nz, f"step {step}: {pool} {got} != {want_nz}"


def _flow_amount(trace: Any, step: int, conn: str) -> int:
    return sum(
        e["amount"]
        for e in trace.events
        if e["kind"] == "flow" and e["step"] == step and e["conn"] == conn
    )


def _check_conservation(case: Mapping[str, Any]) -> None:
    cd = compile_diagram(case["diagram"], case.get("params") or None)
    kinds = {n: cd.kind(n) for n in cd.nodes}
    delay_type = {d: cd.outgoing[d][0].type for d in kinds if kinds[d] == "delay"}
    runner = NativeRunner()
    balance: dict[str, int] = {}
    inputs = _inputs(case)
    for result in runner.stepper(
        case["diagram"], seed=case["seed"], params=case.get("params") or None, inputs=inputs
    ):
        if result.step >= case["steps"]:
            break
        if result.step == -1:
            for held in result.state.amounts.values():
                for t, a in held.items():
                    balance[t] = balance.get(t, 0) + a
        for e in result.events:
            if e["kind"] == "flow":
                if kinds.get(e["from"]) in ("source", "converter"):
                    balance[e["type"]] = balance.get(e["type"], 0) + e["amount"]
                if kinds.get(e["to"]) in ("drain", "converter"):
                    balance[e["type"]] = balance.get(e["type"], 0) - e["amount"]
            elif e["kind"] == "loss":
                balance[e["type"]] = balance.get(e["type"], 0) - e["amount"]
        held_now: dict[str, int] = {}
        for pool in result.state.amounts.values():
            for t, a in pool.items():
                held_now[t] = held_now.get(t, 0) + a
        for d, queue in result.state.delays.items():
            for _, a in queue:
                held_now[delay_type[d]] = held_now.get(delay_type[d], 0) + a
        for t in sorted(set(balance) | set(held_now)):
            assert held_now.get(t, 0) == balance.get(t, 0), (
                f"step {result.step}: type {t} held {held_now.get(t, 0)}, expected {balance.get(t, 0)}"
            )


def _check_property(case: Mapping[str, Any], trace: Any, prop: Mapping[str, Any]) -> None:
    kind = prop["kind"]
    steps = sorted(s for s in _states(trace) if s >= 0)
    if kind == "conservation":
        _check_conservation(case)
    elif kind == "deterministic":
        assert _run(case).hash == trace.hash
    elif kind == "seed_sensitive":
        # The header carries the seed, so compare the events after it.
        assert _run(case, seed=prop["other_seed"]).events != trace.events
    elif kind == "order_invariant":
        d = dict(case["diagram"])
        d["nodes"] = list(reversed(d["nodes"]))
        d["connections"] = list(reversed(d.get("connections", [])))
        assert _run(case, diagram=d).hash == trace.hash
    elif kind == "flow_bounds":
        for s in steps:
            amount = _flow_amount(trace, s, prop["conn"])
            assert prop["min"] <= amount <= prop["max"], f"step {s}: {prop['conn']} moved {amount}"
    elif kind == "amount_bounds":
        for s in steps:
            total = sum(_states(trace)[s]["amounts"][prop["pool"]].values())
            assert prop["min"] <= total <= prop["max"], f"step {s}: {prop['pool']} holds {total}"
    elif kind == "pools_total":
        held = _states(trace)[prop["step"]]["amounts"]
        assert sum(sum(held[p].values()) for p in prop["pools"]) == prop["equals"]
    elif kind == "gate_balance":
        g = prop["gate"]
        for s in steps:
            ins = sum(
                e["amount"]
                for e in trace.events
                if e["kind"] == "flow" and e["step"] == s and e["to"] == g
            )
            outs = sum(
                e["amount"]
                for e in trace.events
                if e["kind"] == "flow" and e["step"] == s and e["from"] == g
            )
            lost = sum(
                e["amount"]
                for e in trace.events
                if e["kind"] == "loss" and e["step"] == s and e["node"] == g
            )
            assert ins == outs + lost, f"step {s}: into {g} {ins}, out {outs}, lost {lost}"
    elif kind == "no_event":
        hits = [e for e in trace.events if _matches(prop["match"], e)]
        assert not hits, f"unexpected events: {hits}"
    elif kind == "steps_run":
        assert trace.steps_run == prop["count"]
    else:
        raise AssertionError(f"unknown property kind {kind!r}")


@pytest.mark.parametrize("path", CASES, ids=[p.stem for p in CASES])
def test_case(path: Path) -> None:
    case = _load(path)
    assert case["id"] == path.stem
    if "error" in case:
        if case["error"] == "diagram":
            with pytest.raises(DiagramError):
                compile_diagram(case["diagram"], case.get("params") or None)
        else:
            with pytest.raises(InputError):
                _run(case)
        return
    trace = _run(case)
    _check_amounts(case, trace)
    for want in case["expect"].get("events_include", []):
        assert any(_matches(want, e) for e in trace.events), f"no event matches {want}"
    for prop in case["expect"].get("properties", []):
        _check_property(case, trace, prop)


def test_every_section_12_id_has_a_case() -> None:
    text = (ROOT / "docs" / "semantics.md").read_text(encoding="utf-8")
    section = text.split("## 12. Conformance cases", 1)[1].split("## 13.", 1)[0]
    ids = re.findall(r"^\| `([a-z0-9-]+)` \|", section, flags=re.M)
    assert len(ids) >= 50
    missing = [i for i in ids if not (ROOT / "conformance" / "cases" / f"{i}.json").exists()]
    assert not missing, f"no conformance case for: {', '.join(missing)}"
