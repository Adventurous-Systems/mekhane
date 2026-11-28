"""cons-01 as a property test: conservation (semantics 8.6) on generated diagrams.

Also checks two invariants that hold for every diagram: amounts never go negative, and no pool holds
more than its ``max``.
"""

from __future__ import annotations

from typing import Any

from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from mekhane.runners import NativeRunner
from mekhane.schema import DiagramError
from mekhane.semantics import compile_diagram

RATES = ["0", "1", "2", "3", "dice(3)", "range(0, 2)", "every(2, 2)"]
ACTIVATIONS = ["passive", "automatic", "automatic", "start"]


@st.composite
def diagrams(draw: st.DrawFn) -> dict[str, Any]:
    nodes: list[dict[str, Any]] = []
    connections: list[dict[str, Any]] = []
    n_pools = draw(st.integers(2, 4))
    pools = [f"p{i}" for i in range(n_pools)]
    for p in pools:
        initial = {"_": draw(st.integers(0, 8))}
        if draw(st.booleans()):
            initial["w"] = draw(st.integers(0, 4))
        node: dict[str, Any] = {
            "id": p,
            "kind": "pool",
            "activation": draw(st.sampled_from(ACTIVATIONS)),
            "mode": draw(st.sampled_from(["pull", "push"])),
            "how": draw(st.sampled_from(["any", "all"])),
            "initial": initial,
        }
        if draw(st.booleans()):
            node["max"] = sum(initial.values()) + draw(st.integers(0, 6))
        nodes.append(node)

    def rate(allow_all: bool) -> str:
        options = [*RATES, "all"] if allow_all else RATES
        return draw(st.sampled_from(options))

    def conn(
        origin: str, target: str, rtype: str = "_", r: str | None = None, allow_all: bool = True
    ) -> None:
        connections.append(
            {
                "id": f"c{len(connections)}",
                "kind": "resource",
                "from": origin,
                "to": target,
                "type": rtype,
                "rate": r if r is not None else rate(allow_all),
            }
        )

    for i in range(draw(st.integers(0, 2))):
        nodes.append(
            {"id": f"s{i}", "kind": "source", "activation": draw(st.sampled_from(ACTIVATIONS))}
        )
        conn(
            f"s{i}",
            draw(st.sampled_from(pools)),
            draw(st.sampled_from(["_", "w"])),
            allow_all=False,
        )
    for i in range(draw(st.integers(0, 2))):
        nodes.append(
            {"id": f"d{i}", "kind": "drain", "activation": draw(st.sampled_from(ACTIVATIONS))}
        )
        conn(draw(st.sampled_from(pools)), f"d{i}", draw(st.sampled_from(["_", "w"])))
    for _ in range(draw(st.integers(0, 4))):
        a, b = draw(st.sampled_from(pools)), draw(st.sampled_from(pools))
        if a != b:
            conn(a, b, draw(st.sampled_from(["_", "w"])))
    if draw(st.booleans()):
        nodes.append(
            {"id": "cv", "kind": "converter", "activation": draw(st.sampled_from(ACTIVATIONS))}
        )
        conn(draw(st.sampled_from(pools)), "cv", "_")
        conn("cv", draw(st.sampled_from(pools)), "w", allow_all=False)
    if draw(st.booleans()):
        nodes.append(
            {
                "id": "g",
                "kind": "gate",
                "distribution": draw(st.sampled_from(["deterministic", "random"])),
            }
        )
        conn(draw(st.sampled_from(pools)), "g", "_")
        for _ in range(draw(st.integers(1, 3))):
            target = draw(st.sampled_from([*pools, "g_out"]))
            conn(
                "g",
                target if target != "g_out" else pools[0],
                "_",
                r=draw(st.sampled_from(["0", "1", "2", "30", "50"])),
            )
    if draw(st.booleans()):
        nodes.append(
            {"id": "dl", "kind": "delay", "delay": draw(st.sampled_from(["1", "2", "3", "p0"]))}
        )
        conn(draw(st.sampled_from(pools)), "dl", "_")
        conn("dl", draw(st.sampled_from(pools)), "_", r="all")
    if draw(st.booleans()):
        a, b = pools[0], pools[1]
        nodes.append(
            {
                "id": "tr",
                "kind": "trader",
                "activation": draw(st.sampled_from(ACTIVATIONS)),
                "legs": [
                    {
                        "from": a,
                        "to": b,
                        "type": "_",
                        "rate": draw(st.sampled_from(["1", "2", "all"])),
                    },
                    {"from": b, "to": a, "type": "w", "rate": draw(st.sampled_from(["0", "1"]))},
                ],
            }
        )
    fireable = [n["id"] for n in nodes if n["kind"] not in ("gate",)]
    for i in range(draw(st.integers(0, 2))):
        target = draw(st.sampled_from(fireable))
        if target != "dl":
            connections.append(
                {
                    "id": f"t{i}",
                    "kind": "trigger",
                    "from": draw(st.sampled_from(fireable)),
                    "to": target,
                }
            )
    return {
        "schema_version": "0.1",
        "id": "generated",
        "resolution": draw(st.sampled_from(["mm", "sorted", "shuffled"])),
        "nodes": nodes,
        "connections": connections,
    }


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(diagrams(), st.integers(0, 2**32))
def test_conservation(diagram: dict[str, Any], seed: int) -> None:
    try:
        cd = compile_diagram(diagram)
    except DiagramError:
        assume(False)
        return
    kinds = {n: cd.kind(n) for n in cd.nodes}
    caps = {p: cd.pool_max(p) for p in cd.pools}
    delay_type = {d: cd.outgoing[d][0].type for d in kinds if kinds[d] == "delay"}
    balance: dict[str, int] = {}
    for result in NativeRunner().stepper(cd, seed=seed):
        if result.step >= 12:
            break
        if result.step == -1:
            for held in result.state.amounts.values():
                for t, a in held.items():
                    balance[t] = balance.get(t, 0) + a
        for e in result.events:
            if e["kind"] == "flow":
                assert e["amount"] > 0
                if kinds.get(e["from"]) in ("source", "converter"):
                    balance[e["type"]] = balance.get(e["type"], 0) + e["amount"]
                if kinds.get(e["to"]) in ("drain", "converter"):
                    balance[e["type"]] = balance.get(e["type"], 0) - e["amount"]
            elif e["kind"] == "loss":
                balance[e["type"]] = balance.get(e["type"], 0) - e["amount"]
        held_now: dict[str, int] = {}
        for pool, held in result.state.amounts.items():
            assert all(a > 0 for a in held.values()), f"{pool}: {held}"
            cap = caps[pool]
            assert cap is None or sum(held.values()) <= cap, f"{pool} over max: {held}"
            for t, a in held.items():
                held_now[t] = held_now.get(t, 0) + a
        for d, queue in result.state.delays.items():
            for _, a in queue:
                assert a > 0
                held_now[delay_type[d]] = held_now.get(delay_type[d], 0) + a
        for t in sorted(set(balance) | set(held_now)):
            assert held_now.get(t, 0) == balance.get(t, 0), (
                f"step {result.step}, type {t}: held {held_now.get(t, 0)}, balance {balance.get(t, 0)}"
            )
