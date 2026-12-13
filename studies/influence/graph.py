"""The influence graph of a diagram, in the two readings the study compares.

Reading ``A`` is question Q38 of ``docs/semantics.md`` taken literally. Reading ``B`` is the revision
the study proposes; ``B_direct`` leaves out the edges that stand for competition over a shared
balance (``drains``, ``together``, ``room``), and ``B_all`` keeps them.

A vertex is a node id, a connection id, ``$param`` or ``@party``. An edge is ``(kind, from, to)``.
Parties, boxes, authorities and callers come from a side file, because schema 0.2 has none of them.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from mekhane.semantics import expr as ex
from mekhane.semantics.compile import CompiledDiagram, compile_diagram

Edge = tuple[str, str, str]
READINGS = ("A", "B_direct", "B_all")
DEPLETION = ("drains", "together", "room")


def _names(e: ex.Expr) -> list[str]:
    """The pools, registers and parameters an expression reads, as vertex names."""
    out = {r.name.split(".")[0] for r in ex.refs(e)} | {f"${p.name}" for p in ex.params(e)}
    return sorted(out)


def _can_be_active(cd: CompiledDiagram, nid: str) -> bool:
    node = cd.nodes[nid]
    triggered = any(t.to == nid for t in cd.triggers)
    return getattr(node, "activation", "passive") != "passive" or triggered or node.kind == "delay"


def _operated(cd: CompiledDiagram, nid: str) -> list[str]:
    """The resource connections a node operates when it fires (semantics 6 and 8.3)."""
    node = cd.nodes[nid]
    ins = [c.id for c in cd.incoming.get(nid, ())]
    outs = [c.id for c in cd.outgoing.get(nid, ())]
    if node.kind in ("converter", "gate"):
        return ins + outs
    if node.kind in ("source", "delay"):
        return outs
    if node.kind == "drain":
        return ins
    if node.kind == "pool":
        return outs if node.mode == "push" else ins
    return []


def _can_fall_short(cd: CompiledDiagram, conn: Any) -> bool:
    """Whether a connection can move less than requested: a finite origin, or a target with a limit."""
    origin, target = cd.nodes[conn.from_], cd.nodes[conn.to]
    return origin.kind in ("pool", "delay") or getattr(target, "max", None) is not None


def build(diagram: Mapping[str, Any], notes: Mapping[str, Any], reading: str) -> list[Edge]:
    if reading not in READINGS:
        raise ValueError(reading)
    literal = reading == "A"
    cd = compile_diagram(diagram)
    edges: set[Edge] = set()
    for c in cd.resource:
        edges.add(("moves", c.from_, c.id))
        edges.add(("moves", c.id, c.to))
        for name in _names(cd.rates[c.id]):
            edges.add(("rates", name, c.id))
    for nid in sorted(cd.nodes):
        if literal or _can_be_active(cd, nid):
            for conn in _operated(cd, nid):
                edges.add(("fires", nid, conn))
    for target, activators in cd.activators_to.items():
        for a in activators:
            for name in _names(cd.conditions[a.id]):
                edges.add(("permits", name, target))
    for t in cd.triggers:
        edges.add(("calls", t.from_, t.to))
    for r in cd.computed_registers:
        for name in _names(cd.register_exprs[r]):
            edges.add(("computes", name, r))
    for nid in list(cd.ends) + list(cd.assertions):
        for name in _names(cd.conditions[nid]):
            edges.add(("computes", name, nid))

    parties: Mapping[str, str] = notes.get("parties", {})
    interactive = sorted(
        n for n in cd.nodes if getattr(cd.nodes[n], "activation", "passive") == "interactive"
    )
    for nid, party in parties.items():
        edges.add(("holds", f"@{party}", nid))
    if literal:
        for party in sorted(set(parties.values())):
            for nid in interactive:
                edges.add(("acts", f"@{party}", nid))
        return sorted(edges)

    callers: Mapping[str, list[str]] = notes.get("callers", {})
    for nid in interactive:
        for party in callers.get(nid, [parties[nid]] if nid in parties else []):
            edges.add(("acts", f"@{party}", nid))
    for authority in notes.get("authorities", []):
        for nid in notes["boxes"][authority["box"]]:
            edges.add(("governs", authority["held_by"], nid))
    if reading == "B_all":
        for c in cd.resource:
            if cd.nodes[c.from_].kind in ("pool", "delay"):
                edges.add(("drains", c.id, c.from_))
            if getattr(cd.nodes[c.to], "max", None) is not None:
                edges.add(("room", c.to, c.id))
        by_id = {c.id: c for c in cd.resource}
        for nid in sorted(cd.nodes):
            node = cd.nodes[nid]
            atomic = node.kind == "converter" or getattr(node, "how", "any") == "all"
            if not atomic or not _can_be_active(cd, nid):
                continue
            group = _operated(cd, nid)
            for a in group:
                if _can_fall_short(cd, by_id[a]):
                    edges.update(("together", a, b) for b in group if b != a)
    return sorted(edges)


def ancestors(edges: Iterable[Edge], target: str, skip: tuple[str, ...] = ("holds",)) -> set[str]:
    """Every vertex with a path to ``target``. ``holds`` labels ownership and is not followed."""
    back: dict[str, set[str]] = {}
    for kind, a, b in edges:
        if kind not in skip:
            back.setdefault(b, set()).add(a)
    seen: set[str] = set()
    todo = [target]
    while todo:
        for a in back.get(todo.pop(), ()):
            if a not in seen:
                seen.add(a)
                todo.append(a)
    seen.discard(target)
    return seen


def query(
    diagram: Mapping[str, Any], notes: Mapping[str, Any], reading: str, conn: str
) -> dict[str, list[str]]:
    """What can influence one connection: nodes and parameters, the parties that can act on one of
    them, and the parties that hold an authority over one."""
    edges = build(diagram, notes, reading)
    conns = {c["id"] for c in diagram["connections"]}
    up = ancestors(edges, conn)
    out = {
        "nodes": sorted(v for v in up if v not in conns and not v.startswith("@")),
        "actors": sorted(v[1:] for v in up if v.startswith("@")),
    }
    if reading != "A":
        parties = notes.get("parties", {})
        holders = {a["held_by"] for a in notes.get("authorities", [])}
        out["governors"] = sorted({parties[h] for h in holders if h in up and h in parties})
    return out
