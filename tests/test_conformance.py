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


def _run(
    case: Mapping[str, Any],
    diagram: Any = None,
    seed: int | None = None,
    items: str | None = None,
) -> Any:
    return (
        NativeRunner()
        .run(
            case["diagram"] if diagram is None else diagram,
            steps=case["steps"],
            seed=case["seed"] if seed is None else seed,
            params=case.get("params") or None,
            inputs=_inputs(case),
            items=case.get("items") if items is None else items,
        )
        .trace
    )


def _steps(case: Mapping[str, Any]) -> list[Any]:
    """Every step result of the case, the initial state first, as the native stepper yields them."""
    out = []
    for result in NativeRunner().stepper(
        case["diagram"],
        seed=case["seed"],
        params=case.get("params") or None,
        inputs=_inputs(case),
        items=case.get("items"),
    ):
        if result.step >= case["steps"]:
            break
        out.append(result)
    return out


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


def _check_positions(case: Mapping[str, Any], trace: Any) -> None:
    """`expect.held` and `expect.queued`, read from the `state` events (conformance/README.md)."""
    states = _states(trace)
    for step_text, pools in case["expect"].get("held", {}).items():
        step = int(step_text)
        assert step in states, f"no state event for step {step}"
        assert "held" in states[step], f"step {step}: the state event lists no positions"
        for pool, want in pools.items():
            got = states[step]["held"].get(pool, {})
            want_nz = {t: ids for t, ids in want.items() if ids}
            assert got == want_nz, f"step {step}: {pool} holds {got}, expected {want_nz}"
    for step_text, delays in case["expect"].get("queued", {}).items():
        step = int(step_text)
        assert step in states, f"no state event for step {step}"
        assert "queued" in states[step], f"step {step}: the state event lists no queues"
        for delay, want in delays.items():
            got = states[step]["queued"].get(delay, [])
            assert got == want, f"step {step}: {delay} queues {got}, expected {want}"


def _check_items(case: Mapping[str, Any]) -> None:
    """`expect.items`, read from the engine's state after each step."""
    expected = case["expect"].get("items", {})
    if not expected:
        return
    by_step = {r.step: r.state for r in _steps(case)}
    for step_text, wanted in expected.items():
        step = int(step_text)
        assert step in by_step, f"the run did not reach step {step}"
        live = by_step[step].items
        for item, want in wanted.items():
            if want is None:
                assert item not in live, f"step {step}: item {item} is still live"
                continue
            assert item in live, f"step {step}: item {item} is not live"
            if "type" in want:
                assert live[item].type == want["type"], (
                    f"step {step}: {item} is a {live[item].type}"
                )
            if "attrs" in want:
                assert dict(live[item].attrs) == want["attrs"], (
                    f"step {step}: {item} has {dict(live[item].attrs)}, expected {want['attrs']}"
                )


def _check_identity(case: Mapping[str, Any]) -> None:
    """Semantics 16.14: every live item is in one place; ids appear and vanish through named events."""
    cd = compile_diagram(case["diagram"], case.get("params") or None, case.get("items"))
    kinds = {n: cd.kind(n) for n in cd.nodes}
    live_before: list[str] = []
    for result in _steps(case):
        state = result.state
        places = [i for row in state.held.values() for ids in row.values() for i in ids]
        places += [i for queue in state.delays.values() for e in queue if len(e) == 3 for i in e[2]]
        assert len(places) == len(set(places)), f"step {result.step}: an item is in two places"
        assert sorted(places) == sorted(state.items), (
            f"step {result.step}: the live items and the places they are listed differ"
        )
        if result.step >= 0:
            made: list[str] = []
            ended: list[str] = []
            for e in result.events:
                if e["kind"] == "flow":
                    if kinds.get(e["from"]) in ("source", "converter"):
                        made.extend(e.get("items", []))
                    if kinds.get(e["to"]) in ("drain", "converter"):
                        ended.extend(e.get("items", []))
                elif e["kind"] == "loss":
                    ended.extend(e.get("items", []))
            for i in state.items:
                if i not in live_before:
                    assert i in made, f"step {result.step}: {i} appeared without a creating flow"
            for i in live_before:
                if i not in state.items:
                    assert i in ended, f"step {result.step}: {i} vanished without being named"
        live_before = list(state.items)


def _flow_amount(trace: Any, step: int, conn: str) -> int:
    return sum(
        e["amount"]
        for e in trace.events
        if e["kind"] == "flow" and e["step"] == step and e["conn"] == conn
    )


def _check_conservation(case: Mapping[str, Any]) -> None:
    cd = compile_diagram(case["diagram"], case.get("params") or None, case.get("items"))
    kinds = {n: cd.kind(n) for n in cd.nodes}
    delay_type = {d: cd.outgoing[d][0].type for d in kinds if kinds[d] == "delay"}
    balance: dict[str, int] = {}
    for result in _steps(case):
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
            for entry in queue:
                held_now[delay_type[d]] = held_now.get(delay_type[d], 0) + entry[1]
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
    elif kind == "identity":
        _check_identity(case)
    elif kind == "counted_equal":
        counted = _states(_run(case, items="counted"))
        tracked = _states(trace)
        assert sorted(counted) == sorted(tracked), "the counted run has different steps"
        for s in sorted(tracked):
            for part in ("amounts", "registers"):
                assert counted[s][part] == tracked[s][part], f"step {s}: {part} differ when counted"
    elif kind == "header":
        assert _matches(prop.get("match", {}), trace.header), f"header is {trace.header}"
        for key in prop.get("absent", []):
            assert key not in trace.header, f"the header carries '{key}'"
    else:
        raise AssertionError(f"unknown property kind {kind!r}")


@pytest.mark.parametrize("path", CASES, ids=[p.stem for p in CASES])
def test_case(path: Path) -> None:
    case = _load(path)
    assert case["id"] == path.stem
    if "error" in case:
        if case["error"] == "diagram":
            with pytest.raises(DiagramError):
                compile_diagram(case["diagram"], case.get("params") or None, case.get("items"))
        else:
            with pytest.raises(InputError):
                _run(case)
        return
    trace = _run(case)
    _check_amounts(case, trace)
    _check_positions(case, trace)
    _check_items(case)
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


def test_every_section_16_id_has_a_case() -> None:
    text = (ROOT / "docs" / "semantics.md").read_text(encoding="utf-8")
    section = text.split("### 16.16 Conformance cases", 1)[1].split("### 16.17", 1)[0]
    ids = re.findall(r"^\| `(item-[a-z0-9-]+)`", section, flags=re.M)
    assert len(ids) >= 30
    missing = [i for i in ids if not (ROOT / "conformance" / "cases" / f"{i}.json").exists()]
    assert not missing, f"no conformance case for: {', '.join(missing)}"
