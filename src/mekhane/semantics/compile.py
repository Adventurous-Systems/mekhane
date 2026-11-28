"""Compiling a diagram: parse every expression once, check names and forms, and index the graph.

`step()` accepts a `CompiledDiagram` so that a runner compiles once per run. Run-parameter overrides
are applied here, because `step()` itself takes no parameters (semantics sections 4 and 11).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from mekhane.schema.diagram import (
    FIREABLE_KINDS,
    ActivatorConnection,
    AssertionNode,
    DelayNode,
    Diagram,
    EndNode,
    Node,
    PoolNode,
    RegisterNode,
    ResourceConnection,
    TraderNode,
    TriggerConnection,
)
from mekhane.schema.structure import DiagramError, Issue, parse_diagram
from mekhane.semantics import expr as ex


@dataclass(frozen=True)
class CompiledDiagram:
    diagram: Diagram
    params: Mapping[str, int]
    nodes: Mapping[str, Node]
    pools: tuple[str, ...]
    fireable: tuple[str, ...]
    computed_registers: tuple[str, ...]  # in dependency order (Q8)
    interactive_registers: tuple[str, ...]
    resource: tuple[ResourceConnection, ...]
    incoming: Mapping[str, tuple[ResourceConnection, ...]]
    outgoing: Mapping[str, tuple[ResourceConnection, ...]]
    triggers: tuple[TriggerConnection, ...]
    activators_to: Mapping[str, tuple[ActivatorConnection, ...]]
    traders: tuple[str, ...]
    ends: tuple[str, ...]
    assertions: tuple[str, ...]
    rates: Mapping[str, ex.Expr]
    legs: Mapping[str, tuple[ex.Expr, ex.Expr]]
    delay_times: Mapping[str, ex.Expr]
    register_exprs: Mapping[str, ex.Expr]
    conditions: Mapping[str, ex.Expr]  # activator, end and assertion ids

    def kind(self, node_id: str) -> str:
        return self.nodes[node_id].kind

    def pool_max(self, node_id: str) -> int | None:
        n = self.nodes[node_id]
        return n.max if isinstance(n, PoolNode) else None


def compile_diagram(
    data: Mapping[str, Any] | Diagram | CompiledDiagram,
    params: Mapping[str, int] | None = None,
) -> CompiledDiagram:
    """Validate and compile a diagram, applying run-parameter overrides. Raises `DiagramError`."""
    if isinstance(data, CompiledDiagram):
        if not params:
            return data
        data = data.diagram
    diagram = parse_diagram(data)
    issues: list[Issue] = []

    effective = dict(diagram.params)
    for name in sorted(params or {}):
        value = (params or {})[name]
        if name not in diagram.params:
            issues.append(Issue(f"params.{name}", f"'{name}' is not a parameter of the diagram"))
        elif isinstance(value, bool) or not isinstance(value, int):
            issues.append(Issue(f"params.{name}", "a parameter value must be an integer"))
        else:
            effective[name] = value

    nodes: dict[str, Node] = {n.id: n for n in diagram.nodes}
    node_index = {n.id: i for i, n in enumerate(diagram.nodes)}
    conn_index = {c.id: i for i, c in enumerate(diagram.connections)}

    def parse_in(text: str, loc: str, context: str) -> ex.Expr | None:
        try:
            e = ex.parse(text)
        except ex.ExprSyntaxError as err:
            issues.append(Issue(loc, f"cannot parse {text!r}: {err}"))
            return None
        issues.extend(_form_issues(e, loc, context))
        issues.extend(_name_issues(e, loc, nodes, effective))
        return e

    resource = tuple(
        sorted((c for c in diagram.connections if isinstance(c, ResourceConnection)), key=_id)
    )
    rates: dict[str, ex.Expr] = {}
    for c in resource:
        loc = f"connections[{conn_index[c.id]}].rate"
        e = parse_in(c.rate, loc, "rate")
        if e is None:
            continue
        rates[c.id] = e
        origin_kind = nodes[c.from_].kind
        if isinstance(e, ex.All) and origin_kind in ("source", "converter", "gate"):
            # SEMANTICS-OPEN: Q10, Q11
            issues.append(Issue(loc, f"'all' is not a valid rate out of a {origin_kind}"))
        if origin_kind == "delay" and not isinstance(e, ex.All):
            # SEMANTICS-OPEN: Q9
            issues.append(Issue(loc, "the rate out of a delay must be 'all'"))

    legs: dict[str, tuple[ex.Expr, ex.Expr]] = {}
    delay_times: dict[str, ex.Expr] = {}
    register_exprs: dict[str, ex.Expr] = {}
    conditions: dict[str, ex.Expr] = {}
    for n in diagram.nodes:
        loc = f"nodes[{node_index[n.id]}]"
        if isinstance(n, TraderNode):
            parsed = [
                parse_in(leg.rate, f"{loc}.legs[{j}].rate", "leg") for j, leg in enumerate(n.legs)
            ]
            if parsed[0] is not None and parsed[1] is not None:
                legs[n.id] = (parsed[0], parsed[1])
        elif isinstance(n, DelayNode):
            e = parse_in(n.delay, f"{loc}.delay", "plain")
            if e is not None:
                delay_times[n.id] = e
        elif isinstance(n, RegisterNode) and n.expression is not None:
            e = parse_in(n.expression, f"{loc}.expression", "plain")
            if e is not None:
                register_exprs[n.id] = e
        elif isinstance(n, EndNode | AssertionNode):
            e = parse_in(n.condition, f"{loc}.condition", "plain")
            if e is not None:
                conditions[n.id] = e
    for a in diagram.connections:
        if isinstance(a, ActivatorConnection):
            e = parse_in(a.condition, f"connections[{conn_index[a.id]}].condition", "plain")
            if e is not None:
                conditions[a.id] = e

    order = _register_order(register_exprs, node_index, issues)

    if issues:
        raise DiagramError(issues)

    incoming: dict[str, list[ResourceConnection]] = {}
    outgoing: dict[str, list[ResourceConnection]] = {}
    for c in resource:
        outgoing.setdefault(c.from_, []).append(c)
        incoming.setdefault(c.to, []).append(c)
    activators: dict[str, list[ActivatorConnection]] = {}
    for a in sorted(diagram.connections, key=_id):
        if isinstance(a, ActivatorConnection):
            activators.setdefault(a.to, []).append(a)

    ids = sorted(nodes)
    return CompiledDiagram(
        diagram=diagram,
        params=effective,
        nodes=nodes,
        pools=tuple(i for i in ids if isinstance(nodes[i], PoolNode)),
        fireable=tuple(i for i in ids if nodes[i].kind in FIREABLE_KINDS),
        computed_registers=order,
        interactive_registers=tuple(
            i
            for i in ids
            if isinstance(nodes[i], RegisterNode) and nodes[i].activation == "interactive"  # type: ignore[union-attr]
        ),
        resource=resource,
        incoming={k: tuple(v) for k, v in incoming.items()},
        outgoing={k: tuple(v) for k, v in outgoing.items()},
        triggers=tuple(
            sorted((c for c in diagram.connections if isinstance(c, TriggerConnection)), key=_id)
        ),
        activators_to={k: tuple(v) for k, v in activators.items()},
        traders=tuple(i for i in ids if isinstance(nodes[i], TraderNode)),
        ends=tuple(i for i in ids if isinstance(nodes[i], EndNode)),
        assertions=tuple(i for i in ids if isinstance(nodes[i], AssertionNode)),
        rates=rates,
        legs=legs,
        delay_times=delay_times,
        register_exprs=register_exprs,
        conditions=conditions,
    )


def _id(c: ResourceConnection | TriggerConnection | ActivatorConnection) -> str:
    return c.id


def _form_issues(e: ex.Expr, loc: str, context: str) -> list[Issue]:
    """Where `all`, `dice`, `range` and `every` may appear (Q5, Q12)."""
    # SEMANTICS-OPEN: Q5, Q12
    issues: list[Issue] = []
    if ex.contains_all(e):
        if context == "plain":
            issues.append(Issue(loc, "'all' is valid only as a rate"))
        elif not isinstance(e, ex.All):
            issues.append(Issue(loc, "'all' is valid only as an entire rate"))
    random_calls = ex.calls(e, ex.RANDOM_FUNCTIONS)
    if context == "rate" and len(random_calls) > 1:
        issues.append(Issue(loc, "a rate may use 'dice' or 'range' at most once"))
    if context == "leg" and random_calls:
        issues.append(Issue(loc, "a trader leg's rate cannot use 'dice' or 'range'"))
    if context == "plain":
        for c in ex.calls(e, ex.RATE_ONLY_FUNCTIONS):
            issues.append(Issue(loc, f"'{c.func}' is valid only in a rate"))
    return issues


def _name_issues(
    e: ex.Expr, loc: str, nodes: Mapping[str, Node], params: Mapping[str, int]
) -> list[Issue]:
    # SEMANTICS-OPEN: Q6
    issues: list[Issue] = []
    for r in ex.refs(e):
        node = nodes.get(r.name)
        if node is None:
            issues.append(Issue(loc, f"no pool or register has id '{r.name}'"))
        elif r.type is not None and not isinstance(node, PoolNode):
            issues.append(
                Issue(loc, f"'{r.name}.{r.type}' names a type, but '{r.name}' is not a pool")
            )
        elif not isinstance(node, PoolNode | RegisterNode):
            issues.append(
                Issue(
                    loc, f"'{r.name}' is a {node.kind}; expressions read pools and registers only"
                )
            )
    for p in ex.params(e):
        if p.name not in params:
            issues.append(Issue(loc, f"'${p.name}' is not a parameter of the diagram"))
    return issues


def _register_order(
    exprs: Mapping[str, ex.Expr],
    node_index: Mapping[str, int],
    issues: list[Issue],
) -> tuple[str, ...]:
    """Computed registers in dependency order, ties broken by id (Q8)."""
    # SEMANTICS-OPEN: Q8
    deps: dict[str, list[str]] = {}
    for rid in sorted(exprs):
        deps[rid] = sorted({r.name for r in ex.refs(exprs[rid]) if r.name in exprs})
    done: list[str] = []
    remaining = sorted(deps)
    while remaining:
        ready = [r for r in remaining if all(d in done for d in deps[r])]
        if not ready:
            issues.append(
                Issue(
                    f"nodes[{node_index[remaining[0]]}].expression",
                    "registers depend on each other in a cycle: " + ", ".join(remaining),
                )
            )
            break
        done.append(ready[0])
        remaining.remove(ready[0])
    return tuple(done)
