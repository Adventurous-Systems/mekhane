"""Items (semantics section 16): property tests on generated diagrams, and details of the engine
that the hand-derived conformance cases do not reach.

`item-cons-01` as a property test: identity is conserved (16.14). Also: a diagram without filters
gives the same amounts counted as tracked (D17), and every 0.1 run is what engine 0.1.0 gave (D19).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from mekhane import ENGINE_VERSION
from mekhane.recording import make_recording, verify_recording
from mekhane.runners import NativeRunner
from mekhane.schema import DiagramError, State, parse_diagram
from mekhane.semantics import InputError, compile_diagram, initial_state, step
from mekhane.trace.canonical import canonical_json, diagram_hash, sha256_hex

ROOT = Path(__file__).resolve().parents[1]

TYPES: dict[str, Any] = {
    "beam": {
        "kind": "item",
        "attributes": {
            "grade": {"type": "enum", "values": ["a", "b", "c"], "default": "c"},
            "storey": {"type": "int"},
            "tag": {"type": "string"},
        },
    },
    "tok": {
        "kind": "item",
        "attributes": {
            "grade": {"type": "enum", "values": ["a", "b"]},
            "mass": {"type": "int", "default": 5},
        },
    },
}
ACTIVATIONS = ["passive", "automatic", "automatic", "start"]
FILTERS = [
    "@grade == 'a'",
    "@grade <= 'b' and @storey >= 1",
    "not (@tag == 'x') or @storey > p0",
    "10 / @storey > 2",
    "@storey % 2 == 0",
]
ORDERS: list[list[dict[str, str]]] = [
    [{"by": "storey", "dir": "desc"}],
    [{"by": "grade"}, {"by": "storey"}],
    [{"by": "tag", "dir": "desc"}],
]
SETS: list[dict[str, Any]] = [{"grade": "a"}, {"storey": "p0 + 1"}, {"tag": "x", "grade": "b"}]


@st.composite
def item_diagrams(draw: st.DrawFn, filters: bool = True) -> dict[str, Any]:
    nodes: list[dict[str, Any]] = []
    connections: list[dict[str, Any]] = []
    pools = [f"p{i}" for i in range(draw(st.integers(2, 4)))]
    serial = 0
    for p in pools:
        initial: dict[str, Any] = {"_": draw(st.integers(0, 6))}
        if draw(st.booleans()):
            listed = []
            for _ in range(draw(st.integers(0, 4))):
                attrs: dict[str, Any] = {}
                if draw(st.booleans()):
                    attrs["grade"] = draw(st.sampled_from(["a", "b", "c"]))
                if draw(st.booleans()):
                    attrs["storey"] = draw(st.integers(0, 3))
                if draw(st.booleans()):
                    attrs["tag"] = draw(st.sampled_from(["", "x", "IfcBeam"]))
                listed.append({"id": f"B{serial}", "attrs": attrs})
                serial += 1
            initial["beam"] = listed
        elif draw(st.booleans()):
            initial["beam"] = draw(st.integers(0, 3))
        node: dict[str, Any] = {
            "id": p,
            "kind": "pool",
            "activation": draw(st.sampled_from(ACTIVATIONS)),
            "mode": draw(st.sampled_from(["pull", "push"])),
            "how": draw(st.sampled_from(["any", "all"])),
            "initial": initial,
        }
        if draw(st.booleans()):
            held = sum(v if isinstance(v, int) else len(v) for v in initial.values())
            node["max"] = held + draw(st.integers(0, 5))
        nodes.append(node)

    def selection(c: dict[str, Any], from_pool: bool) -> dict[str, Any]:
        if from_pool and filters and draw(st.booleans()):
            c["filter"] = draw(st.sampled_from(FILTERS))
        if from_pool and draw(st.booleans()):
            c["order"] = draw(st.sampled_from(ORDERS))
        if draw(st.booleans()):
            c["set"] = draw(st.sampled_from(SETS))
        return c

    def conn(origin: str, target: str, rtype: str, rate: str, from_pool: bool = False) -> None:
        c = {
            "id": f"c{len(connections)}",
            "kind": "resource",
            "from": origin,
            "to": target,
            "type": rtype,
            "rate": rate,
        }
        connections.append(selection(c, from_pool) if rtype == "beam" else c)

    rates = ["0", "1", "2", "dice(3)", "every(2, 2)"]
    for i in range(draw(st.integers(0, 2))):
        nodes.append(
            {"id": f"s{i}", "kind": "source", "activation": draw(st.sampled_from(ACTIVATIONS))}
        )
        conn(f"s{i}", draw(st.sampled_from(pools)), "beam", draw(st.sampled_from(rates)))
    for i in range(draw(st.integers(0, 2))):
        nodes.append(
            {"id": f"d{i}", "kind": "drain", "activation": draw(st.sampled_from(ACTIVATIONS))}
        )
        conn(
            draw(st.sampled_from(pools)),
            f"d{i}",
            "beam",
            draw(st.sampled_from([*rates, "all"])),
            from_pool=True,
        )
    for _ in range(draw(st.integers(1, 4))):
        a, b = draw(st.sampled_from(pools)), draw(st.sampled_from(pools))
        if a != b:
            conn(a, b, draw(st.sampled_from(["_", "beam", "beam"])), draw(st.sampled_from(rates)))
            if connections[-1]["type"] == "beam":
                selection(connections[-1], True)
    if draw(st.booleans()):
        # One beam in, one token out, each at the literal rate 1: a one-to-one converter (D13).
        nodes.append(
            {"id": "mint", "kind": "converter", "activation": draw(st.sampled_from(ACTIVATIONS))}
        )
        conn(draw(st.sampled_from(pools)), "mint", "beam", "1", from_pool=True)
        if draw(st.booleans()):
            conn(draw(st.sampled_from(pools)), "mint", "_", "1")
        conn("mint", draw(st.sampled_from(pools)), "tok", "1")
    if draw(st.booleans()):
        # Two beams in, so this one destroys and creates.
        nodes.append(
            {"id": "melt", "kind": "converter", "activation": draw(st.sampled_from(ACTIVATIONS))}
        )
        conn(draw(st.sampled_from(pools)), "melt", "beam", "2", from_pool=True)
        conn("melt", draw(st.sampled_from(pools)), "tok", draw(st.sampled_from(["1", "2"])))
    if draw(st.booleans()):
        nodes.append(
            {
                "id": "g",
                "kind": "gate",
                # An active gate pulls for itself; a passive one passes on what is pushed into it.
                "activation": draw(st.sampled_from(ACTIVATIONS)),
                "distribution": draw(st.sampled_from(["deterministic", "random"])),
            }
        )
        conn(draw(st.sampled_from(pools)), "g", "beam", draw(st.sampled_from(rates)), True)
        for _ in range(draw(st.integers(1, 3))):
            conn(
                "g",
                draw(st.sampled_from(pools)),
                "beam",
                draw(st.sampled_from(["0", "1", "2", "30", "50"])),
            )
    if draw(st.booleans()):
        nodes.append(
            {"id": "dl", "kind": "delay", "delay": draw(st.sampled_from(["1", "2", "p0"]))}
        )
        conn(draw(st.sampled_from(pools)), "dl", "beam", draw(st.sampled_from(rates)), True)
        conn("dl", draw(st.sampled_from(pools)), "beam", "all")
    if draw(st.booleans()):
        leg = selection(
            {
                "from": pools[0],
                "to": pools[1],
                "type": "beam",
                "rate": draw(st.sampled_from(["1", "2"])),
            },
            True,
        )
        nodes.append(
            {
                "id": "tr",
                "kind": "trader",
                "activation": draw(st.sampled_from(ACTIVATIONS)),
                "legs": [leg, {"from": pools[1], "to": pools[0], "type": "_", "rate": "1"}],
            }
        )
    return {
        "schema_version": "0.2",
        "id": "generated",
        "resolution": draw(st.sampled_from(["mm", "sorted", "shuffled"])),
        "types": TYPES,
        "nodes": nodes,
        "connections": connections,
    }


def _check_step(cd: Any, state: State, events: list[dict[str, Any]], before: list[str]) -> None:
    kinds = {n: cd.kind(n) for n in cd.nodes}
    places = [i for row in state.held.values() for ids in row.values() for i in ids]
    places += [i for q in state.delays.values() for e in q if len(e) == 3 for i in e[2]]
    assert len(places) == len(set(places)), "an item is in two places"
    assert sorted(places) == sorted(state.items), "live items and their places differ"
    for p in cd.pools:
        for t in cd.item_types:
            assert len(state.held.get(p, {}).get(t, ())) == state.amounts[p].get(t, 0)
        cap = cd.pool_max(p)
        assert cap is None or sum(state.amounts[p].values()) <= cap
    for record in state.items.values():
        info = cd.item_types[record.type]
        assert list(record.attrs) == list(info.attributes), "an item lacks or gains an attribute"
        for name, decl in info.attributes.items():
            value = record.attrs[name]
            if decl.type == "int":
                assert isinstance(value, int)
            elif decl.type == "enum":
                assert value in decl.values
            else:
                assert isinstance(value, str)
    made: list[str] = []
    ended: list[str] = []
    for e in events:
        if e["kind"] == "flow" and e["type"] in cd.item_types:
            assert len(e["items"]) == e["amount"]
            if kinds[e["from"]] in ("source", "converter"):
                made.extend(e["items"])
                assert "set" in e, "a creating flow describes its items in full"
            if kinds[e["to"]] in ("drain", "converter"):
                ended.extend(e["items"])
        elif e["kind"] == "loss" and e["type"] in cd.item_types:
            assert len(e["items"]) == e["amount"]
            ended.extend(e["items"])
        elif e["kind"] == "state":
            assert e["held"] == {
                p: {t: list(i) for t, i in r.items()} for p, r in state.held.items()
            }
    for i in state.items:
        assert i in before or i in made, f"{i} appeared without a creating flow"
    for i in before:
        assert i in state.items or i in ended, f"{i} vanished without being named"


@settings(max_examples=250, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(item_diagrams(), st.integers(0, 2**32))
def test_identity_is_conserved(diagram: dict[str, Any], seed: int) -> None:
    try:
        cd = compile_diagram(diagram)
    except DiagramError:
        assume(False)
    before: list[str] = []
    ever: list[str] = []
    for result in NativeRunner().stepper(cd, seed=seed):
        if result.step >= 10:
            break
        if result.step >= 0:
            _check_step(cd, result.state, result.events, before)
        for i in before:
            if i not in result.state.items:
                ever.append(i)
        assert not [i for i in result.state.items if i in ever], "an id was used twice"
        before = list(result.state.items)
        # The state survives the trip through JSON that the radCAD and cadCAD runners make.
        assert State.model_validate(result.state.to_json()) == result.state


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(item_diagrams(filters=False), st.integers(0, 2**32))
def test_counted_gives_the_same_amounts(diagram: dict[str, Any], seed: int) -> None:
    try:
        compile_diagram(diagram)
    except DiagramError:
        assume(False)

    def states(items: str) -> list[tuple[Any, Any]]:
        trace = NativeRunner().run(diagram, steps=10, seed=seed, items=items).trace
        return [(e["amounts"], e["registers"]) for e in trace.events if e["kind"] == "state"]

    assert states("tracked") == states("counted")


# --- details ---------------------------------------------------------------------------------------


def _beams(*storeys: int) -> list[dict[str, Any]]:
    return [{"id": f"b{n}", "attrs": {"storey": s}} for n, s in enumerate(storeys, start=1)]


def _diagram(nodes: list[dict[str, Any]], connections: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema_version": "0.2",
        "id": "t",
        "resolution": "sorted",
        "types": TYPES,
        "nodes": nodes,
        "connections": connections,
    }


def _events(diagram: dict[str, Any], steps: int = 1, **kwargs: Any) -> list[dict[str, Any]]:
    return NativeRunner().run(diagram, steps=steps, **kwargs).trace.events


def test_a_filter_fault_is_reported_once_even_on_an_idle_connection() -> None:
    # Q22: the filter is evaluated for every item its origin holds, whether or not anything fires.
    diagram = _diagram(
        [
            {"id": "yard", "kind": "pool", "initial": {"beam": _beams(0, 0, 5, 0)}},
            {"id": "out", "kind": "pool"},
        ],
        [
            {"id": "pick", "kind": "resource", "from": "yard", "to": "out", "type": "beam",
             "rate": "1", "filter": "10 / @storey > 1"},
        ],
    )  # fmt: skip
    violations = [e for e in _events(diagram, steps=2) if e["kind"] == "violation"]
    assert [(v["step"], v["source"]) for v in violations] == [(0, "pick"), (1, "pick")]


def test_a_set_expression_fault_gives_zero_and_a_violation() -> None:
    diagram = _diagram(
        [
            {"id": "yard", "kind": "pool", "activation": "automatic", "mode": "push",
             "initial": {"beam": _beams(4)}},
            {"id": "out", "kind": "pool"},
        ],
        [
            {"id": "move", "kind": "resource", "from": "yard", "to": "out", "type": "beam",
             "rate": "1", "set": {"storey": "7 / out"}},
        ],
    )  # fmt: skip
    events = _events(diagram)
    assert [e["source"] for e in events if e["kind"] == "violation"] == ["move"]
    flow = next(e for e in events if e["kind"] == "flow")
    assert flow["set"] == {"storey": 0}


def test_two_rates_of_all_over_the_same_items_move_nothing() -> None:
    # Q27: what each connection requests is fixed before the greedy check hands items out.
    diagram = _diagram(
        [
            {"id": "yard", "kind": "pool", "activation": "automatic", "mode": "push", "how": "all",
             "initial": {"beam": _beams(1, 2)}},
            {"id": "left", "kind": "pool"},
            {"id": "right", "kind": "pool"},
        ],
        [
            {"id": "a", "kind": "resource", "from": "yard", "to": "left", "type": "beam", "rate": "all"},
            {"id": "b", "kind": "resource", "from": "yard", "to": "right", "type": "beam", "rate": "all"},
        ],
    )  # fmt: skip
    assert not [e for e in _events(diagram) if e["kind"] == "flow"]


def test_a_trader_leg_filters_orders_and_sets() -> None:
    diagram = _diagram(
        [
            {"id": "seller", "kind": "pool", "initial": {"beam": _beams(1, 3, 2)}},
            {"id": "buyer", "kind": "pool", "initial": {"_": 4}},
            {"id": "deal", "kind": "trader", "activation": "automatic", "legs": [
                {"from": "seller", "to": "buyer", "type": "beam", "rate": "1",
                 "filter": "@storey >= 2", "order": [{"by": "storey", "dir": "desc"}],
                 "set": {"tag": "sold"}},
                {"from": "buyer", "to": "seller", "rate": "2"},
            ]},
        ],
        [],
    )  # fmt: skip
    events = _events(diagram, steps=3)
    legs = [(e["step"], e["items"], e["set"]) for e in events if e.get("conn") == "deal[0]"]
    assert legs == [(0, ["b2"], {"tag": "sold"}), (1, ["b3"], {"tag": "sold"})]
    # In step 2 the buyer has no money left, so the remaining match stays where it is.
    state, _ = initial_state(diagram)
    for _ in range(3):
        state, _ = step(diagram, state)
    assert state.held == {"buyer": {"beam": ("b2", "b3")}, "seller": {"beam": ("b1",)}}
    assert state.items["b3"].attrs["tag"] == "sold"


def test_a_delay_keeps_items_that_find_no_room() -> None:
    diagram = _diagram(
        [
            {"id": "yard", "kind": "pool", "activation": "start", "mode": "push",
             "initial": {"beam": _beams(1, 2, 3)}},
            {"id": "dl", "kind": "delay", "delay": "1"},
            {"id": "site", "kind": "pool", "max": 2},
        ],
        [
            {"id": "send", "kind": "resource", "from": "yard", "to": "dl", "type": "beam", "rate": "all"},
            {"id": "land", "kind": "resource", "from": "dl", "to": "site", "type": "beam", "rate": "all"},
        ],
    )  # fmt: skip
    states = [e for e in _events(diagram, steps=3) if e["kind"] == "state"]
    assert [s["queued"] for s in states] == [
        {},
        {"dl": ["b1", "b2", "b3"]},
        {"dl": ["b3"]},
        {"dl": ["b3"]},
    ]
    assert states[-1]["held"] == {"site": {"beam": ["b1", "b2"]}}


def test_a_counted_run_says_so_and_names_no_items() -> None:
    diagram = _diagram(
        [
            {"id": "yard", "kind": "pool", "activation": "automatic", "mode": "push",
             "initial": {"beam": _beams(1, 2)}},
            {"id": "out", "kind": "pool"},
        ],
        [
            {"id": "move", "kind": "resource", "from": "yard", "to": "out", "type": "beam",
             "rate": "1", "set": {"grade": "a"}, "order": [{"by": "storey", "dir": "desc"}]},
        ],
    )  # fmt: skip
    tracked = NativeRunner().run(diagram, steps=2).trace
    counted = NativeRunner().run(diagram, steps=2, items="counted").trace
    assert (tracked.header["items"], counted.header["items"]) == ("tracked", "counted")
    assert tracked.header["diagram_hash"] == counted.header["diagram_hash"]
    for e in counted.events:
        assert not {"items", "set", "held", "queued"} & set(e)
    assert counted.final_state is not None and not counted.final_state.items
    with pytest.raises(DiagramError):
        compile_diagram(diagram, None, "sometimes")


def test_step_refuses_a_state_whose_items_do_not_match_its_amounts() -> None:
    diagram = _diagram([{"id": "yard", "kind": "pool", "initial": {"beam": _beams(1, 2)}}], [])
    state, _ = initial_state(diagram)
    broken = {**state.to_json(), "held": {"yard": {"beam": ["b1"]}}}
    with pytest.raises(InputError):
        step(diagram, broken)


def test_writing_out_a_default_does_not_change_the_hash() -> None:
    # Q15, D20: the first enum value is the default whether or not the file says so.
    bare = _diagram([{"id": "yard", "kind": "pool"}], [])
    spelt = json.loads(json.dumps(bare))
    spelt["types"]["tok"]["attributes"]["grade"]["default"] = "a"
    spelt["items"] = "tracked"
    assert diagram_hash(parse_diagram(bare)) == diagram_hash(parse_diagram(spelt))


# --- D19: schema 0.1 is untouched ------------------------------------------------------------------


def _fingerprint(diagram: Any, steps: int, seed: int, params: Any, inputs: Any) -> dict[str, Any]:
    try:
        cd = compile_diagram(diagram, params or None)
        trace = NativeRunner().run(cd, steps=steps, seed=seed, inputs=inputs or {}).trace
    except (DiagramError, InputError) as e:
        return {"error": type(e).__name__}
    assert trace.final_state is not None
    body = "".join(canonical_json(e) + "\n" for e in trace.events)
    return {
        "diagram_hash": diagram_hash(cd.diagram),
        "header": {k: v for k, v in trace.header.items() if k != "engine_version"},
        "events": sha256_hex(body.encode()),
        "state": sha256_hex(canonical_json(trace.final_state.to_json()).encode()),
    }


def test_every_0_1_run_is_what_engine_0_1_0_gave() -> None:
    """The file was written by engine 0.1.0, before items were added: for each 0.1 conformance case
    and each example, the diagram hash, the header without its engine version, and hashes of the
    events and of the final state. Decision D19 says none of them may change."""
    recorded = json.loads((ROOT / "tests" / "data" / "engine-0.1.0-fingerprints.json").read_text())
    assert len(recorded) >= 90
    now: dict[str, Any] = {}
    for path in sorted((ROOT / "conformance" / "cases").glob("*.json")):
        case = json.loads(path.read_text())
        if case["id"].startswith("item-"):
            continue
        inputs = {int(k): v for k, v in case.get("inputs", {}).items()}
        now["case:" + case["id"]] = _fingerprint(
            case["diagram"], case.get("steps", 3), case.get("seed", 0), case.get("params"), inputs
        )
    for path in sorted((ROOT / "examples").glob("*.json")):
        diagram = json.loads(path.read_text())["diagram"]
        if diagram["schema_version"] != "0.1":
            continue
        for seed in (0, 7):
            now[f"example:{path.stem}:{seed}"] = _fingerprint(diagram, 40, seed, None, None)
    assert now == recorded


def test_a_recording_from_an_older_engine_verifies_and_says_so() -> None:
    project = json.loads((ROOT / "examples" / "commons.json").read_text())
    recording = make_recording(project, steps=6, seed=3).to_json()
    assert not verify_recording(recording).engine_version_differs

    header, rest = recording["trace"].split("\n", 1)
    old = canonical_json({**json.loads(header), "engine_version": "0.1.0"}) + "\n" + rest
    older = {**recording, "trace": old, "trace_hash": sha256_hex(old.encode())}
    result = verify_recording(older)
    assert result.ok and result.engine_version_differs
    assert result.recorded_engine_version == "0.1.0" != ENGINE_VERSION
    assert result.to_json()["engine_version"] == ENGINE_VERSION

    lines = old.splitlines()
    lines[3] = lines[3].replace('"step":0', '"step":9')
    forged = "\n".join(lines) + "\n"
    result = verify_recording({**older, "trace": forged, "trace_hash": sha256_hex(forged.encode())})
    assert not result.ok and result.first_difference is not None
