"""Run the influence study: ``uv run python studies/influence/run.py`` from the repository root.

Checks the hand-worked tables in ``expected/`` against the engine and the graph builder, runs the
differential check of each reading of the graph, the flow matrix, and the agent-driven case, and
writes ``results.json`` and ``results.md`` beside this file.
"""

from __future__ import annotations

import copy
import json
import statistics
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import graph  # noqa: E402

from mekhane.semantics.draw import draw  # noqa: E402
from mekhane.semantics.step import initial_state, step  # noqa: E402

Inputs = Mapping[int, Sequence[Mapping[str, Any]]]
CHAINS = ("fee_evm", "fee_solana", "fee_sui")


def load(name: str) -> Any:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def clicks(*nodes: str) -> list[dict[str, str]]:
    return [{"action": "click", "node": n} for n in nodes]


def run(diagram: Mapping[str, Any], inputs: Inputs, steps: int, seed: int = 0) -> list[Any]:
    """The events of every step, and the final state as the last element."""
    state, _ = initial_state(diagram, seed)
    out: list[Any] = []
    for t in range(steps):
        state, events = step(diagram, state, inputs.get(t, ()))
        out.append(events)
    out.append(state)
    return out


def flows(events: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    return {e["conn"]: e["amount"] for e in events if e["kind"] == "flow"}


def nonzero(amounts: Mapping[str, Mapping[str, int]]) -> dict[str, dict[str, int]]:
    return {p: dict(v) for p, v in amounts.items() if v}


# --- 1. The scripted runs against the hand-worked tables -------------------------------------


def check_runs(expected: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name in CHAINS:
        exp = expected[name]
        inputs = {int(k): v for k, v in exp["inputs"].items()}
        result = run(load(f"diagrams/{name}.json"), inputs, 4)
        got_flows = {str(t): flows(result[t]) for t in range(4)}
        got_final = nonzero(result[-1].amounts)
        out[name] = {
            "flows_match": got_flows == exp["flows"],
            "final_match": got_final == exp["final"],
            "flows": got_flows,
            "final": got_final,
        }
    return out


# --- 2. The graph against the hand-worked tables ---------------------------------------------


def check_graph(exp_a: Mapping[str, list[str]], exp_q: Mapping[str, Any]) -> dict[str, Any]:
    diagram, notes = load("diagrams/fee_evm.json"), load("diagrams/fee_evm.notes.json")
    built = graph.build(diagram, notes, "A")
    got: dict[str, list[str]] = {k: [] for k in exp_a}
    for kind, a, b in built:
        got.setdefault(kind, []).append(f"{a} {b}")
    edges = {
        kind: {
            "match": sorted(got.get(kind, [])) == sorted(exp_a[kind]),
            "only_by_hand": sorted(set(exp_a[kind]) - set(got.get(kind, []))),
            "only_by_script": sorted(set(got.get(kind, [])) - set(exp_a[kind])),
        }
        for kind in sorted(set(exp_a) | set(got))
    }
    queries: dict[str, Any] = {}
    for name, readings in exp_q.items():
        d, n = load(f"diagrams/{name}.json"), load(f"diagrams/{name}.notes.json")
        for reading, conns in readings.items():
            for conn, want in conns.items():
                have = graph.query(d, n, reading, conn)
                queries[f"{name}/{reading}/{conn}"] = {"match": have == want, "got": have}
    return {"edges_a_fee_evm": edges, "queries": queries}


# --- 3. The differential check: does the graph miss anything the engine shows? ----------------


def series(diagram: Mapping[str, Any], inputs: Inputs, steps: int) -> dict[str, tuple[int, ...]]:
    result = run(diagram, inputs, steps)
    conns = [c["id"] for c in diagram["connections"] if c["kind"] == "resource"]
    per_step = [flows(result[t]) for t in range(steps)]
    return {c: tuple(f.get(c, 0) for f in per_step) for c in conns}


def perturbations(
    diagram: Mapping[str, Any], base: Inputs, steps: int
) -> list[tuple[str, str, Mapping[str, Any], Inputs]]:
    """(vertex, label, changed diagram, changed inputs): one change to one vertex at a time."""
    out: list[tuple[str, str, Mapping[str, Any], Inputs]] = []
    types_at: dict[str, set[str]] = {}
    for c in diagram["connections"]:
        if c["kind"] == "resource":
            for end in (c["from"], c["to"]):
                types_at.setdefault(end, set()).add(c.get("type", "_"))
    for i, node in enumerate(diagram["nodes"]):
        if node["kind"] == "pool":
            initial = node.get("initial", {})
            for rtype in sorted(set(initial) | types_at.get(node["id"], set())):
                for label, value in (("zero", 0), ("more", initial.get(rtype, 0) * 2 + 500)):
                    if value == initial.get(rtype, 0):
                        continue
                    changed = copy.deepcopy(dict(diagram))
                    changed["nodes"][i].setdefault("initial", {})[rtype] = value
                    out.append((node["id"], f"{rtype} {label}", changed, base))
        if node.get("activation") == "interactive":
            nid = node["id"]
            had = any(a["node"] == nid for acts in base.values() for a in acts)
            toggled: dict[int, list[Mapping[str, Any]]] = {}
            for t in range(steps):
                kept = [a for a in base.get(t, ()) if a["node"] != nid]
                toggled[t] = kept if had else [*kept, *clicks(nid)]
            out.append((nid, "clicks removed" if had else "clicked every step", diagram, toggled))
    for name, value in diagram.get("params", {}).items():
        for label, new in (("zero", 0), ("double", value * 2)):
            changed = copy.deepcopy(dict(diagram))
            changed["params"][name] = new
            out.append((f"${name}", label, changed, base))
    return out


def differential(name: str, scripts: Mapping[str, Inputs], steps: int) -> dict[str, Any]:
    diagram, notes = load(f"diagrams/{name}.json"), load(f"diagrams/{name}.notes.json")
    conns = [c["id"] for c in diagram["connections"] if c["kind"] == "resource"]
    observed: dict[str, set[str]] = {}
    examples: dict[tuple[str, str], str] = {}
    for script, base in scripts.items():
        before = series(diagram, base, steps)
        for vertex, label, changed, inputs in perturbations(diagram, base, steps):
            after = series(changed, inputs, steps)
            for c in conns:
                if after[c] != before[c]:
                    observed.setdefault(vertex, set()).add(c)
                    examples.setdefault((vertex, c), f"{label}, script '{script}'")
    out: dict[str, Any] = {"observed_pairs": sum(len(v) for v in observed.values())}
    for reading in graph.READINGS:
        edges = graph.build(diagram, notes, reading)
        up = {c: graph.ancestors(edges, c) for c in conns}
        missed = sorted(
            f"{v} -> {c} ({examples[(v, c)]})"
            for v, cs in observed.items()
            for c in cs
            if v not in up[c]
        )
        vertices = sorted(observed.keys() | {p[0] for p in perturbations(diagram, {}, steps)})
        predicted = sum(1 for v in vertices for c in conns if v in up[c])
        out[reading] = {"missed": missed, "predicted_pairs": predicted}
    return out


def scripts_for(name: str, expected: Mapping[str, Any], steps: int) -> dict[str, Inputs]:
    diagram = load(f"diagrams/{name}.json")
    interactive = [n["id"] for n in diagram["nodes"] if n.get("activation") == "interactive"]
    out: dict[str, Inputs] = {
        "nothing": {},
        "everything": {t: clicks(*interactive) for t in range(steps)},
    }
    if name in expected:
        out["scripted"] = {int(k): v for k, v in expected[name]["inputs"].items()}
    return out


# --- 4. The flow matrix of Q39 ----------------------------------------------------------------


def matrix(
    diagram: Mapping[str, Any], notes: Mapping[str, Any], result: Sequence[Any]
) -> dict[str, Any]:
    """Q39 as amended on 13 December 2026: a converter with one incoming connection, all of whose
    connections carry one type, passes amounts through; any other converter burns and mints."""
    kinds = {n["id"]: n["kind"] for n in diagram["nodes"]}
    party = lambda n: notes["parties"].get(n, "~")  # noqa: E731
    conns = [c for c in diagram["connections"] if c["kind"] == "resource"]
    through = {
        nid
        for nid, kind in kinds.items()
        if kind == "converter"
        and len([c for c in conns if c["to"] == nid]) == 1
        and len({c.get("type", "_") for c in conns if nid in (c["from"], c["to"])}) == 1
    }
    moved: dict[str, int] = {}
    minted: dict[str, int] = {}
    burned: dict[str, int] = {}

    def add(table: dict[str, int], key: str, amount: int) -> None:
        table[key] = table.get(key, 0) + amount

    for events in result[:-1]:
        flows = [e for e in events if e["kind"] == "flow"]
        for e in events:
            if e["kind"] == "loss":
                add(burned, f"{party(e['node'])}:{e['type']}", e["amount"])
        for conv in sorted(through):
            ins = [f for f in flows if f["to"] == conv]
            outs = [f for f in flows if f["from"] == conv]
            if not ins:
                continue
            rtype, origin = ins[0]["type"], ins[0]["from"]
            for f in outs:
                add(moved, f"{party(origin)}>{party(f['to'])}:{rtype}", f["amount"])
            rest = ins[0]["amount"] - sum(f["amount"] for f in outs)
            if rest > 0:
                add(burned, f"{party(conv)}:{rtype}", rest)
            elif rest < 0:
                add(minted, f"{party(conv)}:{rtype}", -rest)
        for e in flows:
            a, b, rtype, amount = e["from"], e["to"], e["type"], e["amount"]
            if a in through or b in through:
                continue
            if kinds[a] in ("source", "converter"):
                add(minted, f"{party(a)}:{rtype}", amount)
            elif kinds[b] in ("drain", "converter"):
                add(burned, f"{party(b)}:{rtype}", amount)
            else:
                add(moved, f"{party(a)}>{party(b)}:{rtype}", amount)
    return {"moved": moved, "minted": minted, "burned": burned}


# --- 5. The agent-driven case ------------------------------------------------------------------

Policy = Callable[[Mapping[str, int], int, int, Mapping[str, int]], list[str]]


def alice_policy(obs: Mapping[str, int], t: int, seed: int, s: Mapping[str, int]) -> list[str]:
    """Pays while the fee she can see is within her tolerance. With probability ``noise`` in 10,000
    she does the opposite of what the rule says."""
    wants = obs["fee_pct"] <= s["tolerance"]
    if draw(seed, t, "policy:alice:noise", 0) % 10000 < s["noise"]:
        wants = not wants
    return ["alice"] if wants else []


def carol_policy(obs: Mapping[str, int], t: int, seed: int, s: Mapping[str, int]) -> list[str]:
    return ["carol_vp"] if t == 1 else []


def dave_policy(obs: Mapping[str, int], t: int, seed: int, s: Mapping[str, int]) -> list[str]:
    """Votes at a moment nobody can predict: each step with probability ``dave_p`` in 10,000."""
    if obs["dave_vp"] > 0 and draw(seed, t, "policy:dave:vote", 0) % 10000 < s["dave_p"]:
        return ["dave_vp"]
    return []


POLICIES: dict[str, tuple[Policy, tuple[str, ...]]] = {
    "p_alice": (alice_policy, ("fee_pct",)),
    "p_carol": (carol_policy, ()),
    "p_dave": (dave_policy, ("dave_vp",)),
}


def agent_run(
    diagram: Mapping[str, Any], settings: Mapping[str, int], steps: int, seed: int
) -> tuple[dict[int, list[dict[str, str]]], list[Any]]:
    """Policies beside ``step()``, as Q46 proposes: each sees its slice of the start-of-step state
    and returns clicks. Returns the inputs it recorded and the run."""
    state, _ = initial_state(diagram, seed)
    recorded: dict[int, list[dict[str, str]]] = {}
    out: list[Any] = []
    for t in range(steps):
        acts: list[str] = []
        for pid in sorted(POLICIES):
            policy, observes = POLICIES[pid]
            obs = {
                name: state.registers[name]
                if name in state.registers
                else sum(state.amounts[name].values())
                for name in observes
            }
            acts.extend(policy(obs, t, seed, settings))
        recorded[t] = clicks(*acts)
        state, events = step(diagram, state, recorded[t])
        out.append(events)
    out.append(state)
    return recorded, out


def agent_case(expected: Mapping[str, Any]) -> dict[str, Any]:
    exp = expected["agent"]
    base = load("diagrams/fee_evm.json")
    recorded, result = agent_run(base, exp["settings"], exp["steps"], exp["seed"])
    got_clicks = {str(t): [a["node"] for a in acts] for t, acts in recorded.items()}
    final = nonzero(result[-1].amounts)
    replay = run(base, recorded, exp["steps"], exp["seed"])
    out: dict[str, Any] = {
        "clicks_match": got_clicks == exp["clicks"],
        "final_match": all(final.get(p) == v for p, v in exp["final"].items()),
        "replay_from_recorded_inputs_identical": replay[:-1] == result[:-1]
        and replay[-1] == result[-1],
    }

    rows = []
    seeds, steps = range(20), 20
    for quorum in (50, 80, 100):
        for tolerance in (2, 3):
            for noise in (0, 2000):
                diagram = copy.deepcopy(base)
                diagram["params"]["quorum"] = quorum
                settings = {"tolerance": tolerance, "noise": noise, "dave_p": 3000}
                treasury, bob, fee = [], [], []
                for seed in seeds:
                    _, r = agent_run(diagram, settings, steps, seed)
                    amounts = r[-1].amounts
                    treasury.append(amounts["treasury"].get("tok", 0))
                    bob.append(amounts["bob"].get("tok", 0))
                    fee.append(amounts["fee"].get("pct", 0))
                rows.append(
                    {
                        "quorum": quorum,
                        "tolerance": tolerance,
                        "noise": noise,
                        "treasury": [
                            min(treasury),
                            int(statistics.median_low(treasury)),
                            max(treasury),
                        ],
                        "bob": [min(bob), int(statistics.median_low(bob)), max(bob)],
                        "fee": [min(fee), int(statistics.median_low(fee)), max(fee)],
                    }
                )
    # Q57: a design is a quorum; behaviour is not chosen. Compare designs within one behaviour.
    for row in rows:
        same = [r for r in rows if (r["tolerance"], r["noise"]) == (row["tolerance"], row["noise"])]
        row["beaten"] = any(
            o["treasury"][1] >= row["treasury"][1]
            and o["bob"][1] >= row["bob"][1]
            and (o["treasury"][1], o["bob"][1]) != (row["treasury"][1], row["bob"][1])
            for o in same
        )
    out["sweep"] = rows
    return out


def main() -> None:
    expected = load("expected/runs.json")
    results: dict[str, Any] = {"runs": check_runs(expected)}
    results["graph"] = check_graph(
        load("expected/graph_a_fee_evm.json"), load("expected/queries.json")
    )
    steps = 14
    results["differential"] = {
        name: differential(name, scripts_for(name, expected, steps), steps)
        for name in (*CHAINS, "starve")
    }
    results["matrix"] = {}
    for name in CHAINS:
        d, notes = load(f"diagrams/{name}.json"), load(f"diagrams/{name}.notes.json")
        inputs = {int(k): v for k, v in expected[name]["inputs"].items()}
        got = matrix(d, notes, run(d, inputs, 4))
        results["matrix"][name] = {"match": got == expected[name]["matrix"], "got": got}
    exp = expected["bypass"]
    bypass = run(load("diagrams/bypass.json"), {int(k): v for k, v in exp["inputs"].items()}, 2)
    results["bypass"] = {"match": {str(t): flows(bypass[t]) for t in range(2)} == exp["flows"]}
    results["agent"] = agent_case(expected)
    (HERE / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")

    lines = ["# Influence study: results", "", "Written by `run.py`. Do not edit by hand.", ""]
    lines += ["## Hand-worked tables against the engine and the script", ""]
    for name, r in results["runs"].items():
        lines.append(
            f"- `{name}` run: flows match {r['flows_match']}, final amounts match {r['final_match']}"
        )
    for kind, r in results["graph"]["edges_a_fee_evm"].items():
        lines.append(f"- graph A, `{kind}` edges of `fee_evm`: match {r['match']}")
    for key, r in results["graph"]["queries"].items():
        lines.append(f"- query `{key}`: match {r['match']}")
    for name, r in results["matrix"].items():
        lines.append(f"- flow matrix of `{name}`: match {r['match']}")
    lines.append(
        f"- `bypass` run, a pull that goes round an activator: match {results['bypass']['match']}"
    )
    lines.append(
        f"- agent case: clicks match {results['agent']['clicks_match']}, final amounts match {results['agent']['final_match']}"
    )
    lines.append(
        f"- agent case replayed from its recorded inputs: identical {results['agent']['replay_from_recorded_inputs_identical']}"
    )
    lines += ["", "## Differential check", ""]
    lines += [
        "| Diagram | Observed pairs | Reading | Predicted pairs | Missed |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name, r in results["differential"].items():
        for reading in graph.READINGS:
            lines.append(
                f"| `{name}` | {r['observed_pairs']} | {reading} | {r[reading]['predicted_pairs']} | {len(r[reading]['missed'])} |"
            )
    lines.append("")
    for name, r in results["differential"].items():
        for reading in graph.READINGS:
            for m in r[reading]["missed"]:
                lines.append(f"- `{name}`, {reading}, missed: {m}")
    lines += ["", "## Sweep of the agent case", ""]
    lines += ["20 seeds, 20 steps. Each cell is lowest, median, highest.", ""]
    lines += [
        "| Quorum | Tolerance | Noise | Treasury | Bob | Fee | Beaten within its behaviour |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in results["agent"]["sweep"]:
        cell = lambda v: f"{v[0]}, {v[1]}, {v[2]}"  # noqa: E731
        lines.append(
            f"| {r['quorum']} | {r['tolerance']} | {r['noise']} | {cell(r['treasury'])} | {cell(r['bob'])} | {cell(r['fee'])} | {'yes' if r['beaten'] else 'no'} |"
        )
    (HERE / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print((HERE / "results.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
