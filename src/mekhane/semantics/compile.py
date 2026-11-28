"""Compiling a diagram: parse every expression once, check names and forms, and index the graph.

`step()` accepts a `CompiledDiagram` so that a runner compiles once per run. Run-parameter overrides
are applied here, because `step()` itself takes no parameters (semantics sections 4 and 11).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from mekhane.schema.diagram import (
    FIREABLE_KINDS,
    ActivatorConnection,
    AssertionNode,
    Attribute,
    ConverterNode,
    DelayNode,
    Diagram,
    EndNode,
    EnumAttribute,
    IntAttribute,
    ItemType,
    Leg,
    Node,
    PoolNode,
    RegisterNode,
    ResourceConnection,
    TraderNode,
    TriggerConnection,
)
from mekhane.schema.structure import DiagramError, Issue, parse_diagram
from mekhane.semantics import expr as ex

AttrValue = int | str


@dataclass(frozen=True)
class ItemTypeInfo:
    """An item type as `step()` reads it: attributes and defaults in ascending name order."""

    name: str
    attributes: Mapping[str, Attribute]
    defaults: Mapping[str, AttrValue]


@dataclass(frozen=True)
class OrderSpec:
    """One key of a connection's `order`. ``values`` is set for an enum, which sorts by position."""

    attr: str
    desc: bool
    values: tuple[str, ...] | None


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
    # Items (semantics section 16). ``item_types`` is empty in counted mode, where every type is
    # fungible, and so are the four tables after it. They are keyed by connection id, or by
    # "<trader id>[<leg>]" for a trader leg; ``selection_keys`` lists those keys in evaluation order.
    items_mode: str = "tracked"
    item_types: Mapping[str, ItemTypeInfo] = field(default_factory=dict)
    selection_keys: tuple[str, ...] = ()
    selection_source: Mapping[str, str] = field(default_factory=dict)
    selection_ends: Mapping[str, tuple[str, str]] = field(default_factory=dict)  # (origin, type)
    eager_filters: tuple[str, ...] = ()  # filters that can fault, so are evaluated every step (Q22)
    filters: Mapping[str, ex.Expr] = field(default_factory=dict)
    orders: Mapping[str, tuple[OrderSpec, ...]] = field(default_factory=dict)
    set_literals: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    set_exprs: Mapping[str, tuple[tuple[str, ex.Expr], ...]] = field(default_factory=dict)
    one_to_one: Mapping[str, tuple[str, str]] = field(default_factory=dict)  # converter: (in, out)

    def kind(self, node_id: str) -> str:
        return self.nodes[node_id].kind

    def pool_max(self, node_id: str) -> int | None:
        n = self.nodes[node_id]
        return n.max if isinstance(n, PoolNode) else None


def compile_diagram(
    data: Mapping[str, Any] | Diagram | CompiledDiagram,
    params: Mapping[str, int] | None = None,
    items: str | None = None,
) -> CompiledDiagram:
    """Validate and compile a diagram, applying run-parameter overrides. Raises `DiagramError`.

    ``items`` overrides the diagram's `items` field for this run: "tracked" or "counted" (16.12).
    """
    if isinstance(data, CompiledDiagram):
        if not params and items in (None, data.items_mode):
            return data
        if not params:
            params = data.params
        if items is None:
            items = data.items_mode
        data = data.diagram
    diagram = parse_diagram(data)
    issues: list[Issue] = []
    items_mode = diagram.items if items is None else items
    if items_mode not in ("tracked", "counted"):
        issues.append(Issue("items", '\'items\' is "tracked" or "counted"'))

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

    # --- items (semantics section 16) ---------------------------------------------------------
    selection_keys: list[str] = []
    selection_source: dict[str, str] = {}
    selection_ends: dict[str, tuple[str, str]] = {}
    filters: dict[str, ex.Expr] = {}
    orders: dict[str, tuple[OrderSpec, ...]] = {}
    set_literals: dict[str, dict[str, str]] = {}
    set_exprs: dict[str, tuple[tuple[str, ex.Expr], ...]] = {}

    def selection(c: ResourceConnection | Leg, key: str, source: str, loc: str) -> None:
        itype = diagram.item_type(c.type)
        if itype is None:
            return  # `filter`, `order` and `set` on a fungible type are rejected by the structure
        selection_keys.append(key)
        selection_source[key] = source
        selection_ends[key] = (c.from_, c.type)
        if c.filter is not None:
            if items_mode == "counted":
                issues.append(Issue(f"{loc}.filter", "a diagram with a filter cannot run counted"))
            f = _compile_filter(c.filter, f"{loc}.filter", itype, c.type, nodes, effective, issues)
            if f is not None:
                filters[key] = f
        specs = []
        for k in c.order:
            decl = itype.attributes.get(k.by)
            if decl is not None:
                values = decl.values if isinstance(decl, EnumAttribute) else None
                specs.append(OrderSpec(k.by, k.dir == "desc", values))
        if specs:
            orders[key] = tuple(specs)
        literals: dict[str, str] = {}
        exprs: list[tuple[str, ex.Expr]] = []
        for name in sorted(c.set):
            decl = itype.attributes.get(name)
            value = c.set[name]
            if isinstance(decl, IntAttribute):
                e = parse_in(str(value), f"{loc}.set.{name}", "plain")
                if e is not None:
                    exprs.append((name, e))
            elif decl is not None and isinstance(value, str):
                literals[name] = value
        if literals:
            set_literals[key] = literals
        if exprs:
            set_exprs[key] = tuple(exprs)

    for c in resource:
        selection(c, c.id, c.id, f"connections[{conn_index[c.id]}]")
    for n in sorted(diagram.nodes, key=lambda n: n.id):
        if isinstance(n, TraderNode):
            for j, leg in enumerate(n.legs):
                selection(leg, f"{n.id}[{j}]", n.id, f"nodes[{node_index[n.id]}].legs[{j}]")

    if issues:
        raise DiagramError(issues)

    tracked = items_mode == "tracked"
    item_types: dict[str, ItemTypeInfo] = {}
    if tracked:
        for name in sorted(diagram.types):
            declared = diagram.types[name]
            if isinstance(declared, ItemType):
                attributes = dict(sorted(declared.attributes.items()))
                item_types[name] = ItemTypeInfo(
                    name, attributes, {a: d.default for a, d in attributes.items()}
                )
    one_to_one: dict[str, tuple[str, str]] = {}
    for n in diagram.nodes:
        if isinstance(n, ConverterNode):
            # SEMANTICS-OPEN: Q24. One-to-one is a matter of shape: one item connection in, one
            # out, each at the literal rate 1.
            ins = [c for c in resource if c.to == n.id and c.type in item_types]
            outs = [c for c in resource if c.from_ == n.id and c.type in item_types]
            if (
                len(ins) == 1
                and len(outs) == 1
                and all(rates[c.id] == ex.Num(1) for c in (ins[0], outs[0]))
            ):
                one_to_one[n.id] = (ins[0].id, outs[0].id)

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
        items_mode=items_mode,
        item_types=item_types,
        selection_keys=tuple(selection_keys) if tracked else (),
        selection_source=selection_source if tracked else {},
        selection_ends=selection_ends if tracked else {},
        eager_filters=tuple(
            k for k in selection_keys if tracked and k in filters and ex.can_fault(filters[k])
        ),
        filters=filters if tracked else {},
        orders=orders if tracked else {},
        set_literals=set_literals if tracked else {},
        set_exprs=set_exprs if tracked else {},
        one_to_one=one_to_one,
    )


def _id(c: ResourceConnection | TriggerConnection | ActivatorConnection) -> str:
    return c.id


def _form_issues(e: ex.Expr, loc: str, context: str) -> list[Issue]:
    """Where `all`, `dice`, `range` and `every` may appear (Q5, Q12), and `@name` and text (Q23).

    ``context`` is "rate", "leg", "plain" or "filter"; a filter is a plain expression that may also
    read an item.
    """
    # SEMANTICS-OPEN: Q5, Q12, Q23
    issues: list[Issue] = []
    plain = context in ("plain", "filter")
    if ex.contains_all(e):
        if plain:
            issues.append(Issue(loc, "'all' is valid only as a rate"))
        elif not isinstance(e, ex.All):
            issues.append(Issue(loc, "'all' is valid only as an entire rate"))
    random_calls = ex.calls(e, ex.RANDOM_FUNCTIONS)
    if context == "rate" and len(random_calls) > 1:
        issues.append(Issue(loc, "a rate may use 'dice' or 'range' at most once"))
    if context == "leg" and random_calls:
        issues.append(Issue(loc, "a trader leg's rate cannot use 'dice' or 'range'"))
    if plain:
        for c in ex.calls(e, ex.RATE_ONLY_FUNCTIONS):
            issues.append(Issue(loc, f"'{c.func}' is valid only in a rate"))
    if context != "filter":
        for a in ex.attrs(e):
            issues.append(Issue(loc, f"'@{a.name}' is valid only in a filter"))
        if ex.texts(e):
            issues.append(Issue(loc, "a text literal is valid only in a filter"))
    return issues


def _compile_filter(
    text: str,
    loc: str,
    itype: ItemType,
    type_name: str,
    nodes: Mapping[str, Node],
    params: Mapping[str, int],
    issues: list[Issue],
) -> ex.Expr | None:
    """Parse a filter, check how it uses text (16.5, Q21), and prepare enum orderings."""
    try:
        e = ex.parse(text)
    except ex.ExprSyntaxError as err:
        issues.append(Issue(loc, f"cannot parse {text!r}: {err}"))
        return None
    found: list[Issue] = [*_form_issues(e, loc, "filter"), *_name_issues(e, loc, nodes, params)]
    for a in ex.attrs(e):
        if a.name not in itype.attributes:
            found.append(Issue(loc, f"'{type_name}' has no attribute '{a.name}'"))
    if not found and _filter_kind(e, itype, loc, found) == "text":
        found.append(Issue(loc, "a filter must give a number, not text"))
    issues.extend(found)
    if found:
        return None

    def enum_of(x: ex.Expr) -> EnumAttribute | None:
        decl = itype.attributes.get(x.name) if isinstance(x, ex.Attr) else None
        return decl if isinstance(decl, EnumAttribute) else None

    def position(x: ex.Expr) -> ex.Expr:
        # SEMANTICS-OPEN: Q21. An enum orders by the position of the value in its declared values.
        if isinstance(x, ex.Binary) and x.op in ex.ORDERINGS:
            left, right = enum_of(x.left), enum_of(x.right)
            if left is not None and isinstance(x.left, ex.Attr) and isinstance(x.right, ex.Text):
                return ex.Binary(
                    x.op, ex.Pos(x.left.name, left.values), ex.Num(left.values.index(x.right.value))
                )
            if right is not None and isinstance(x.right, ex.Attr) and isinstance(x.left, ex.Text):
                return ex.Binary(
                    x.op,
                    ex.Num(right.values.index(x.left.value)),
                    ex.Pos(x.right.name, right.values),
                )
        return x

    return ex.rewrite(e, position)


def _filter_kind(e: ex.Expr, itype: ItemType, loc: str, issues: list[Issue]) -> str:
    """Whether a filter's sub-expression is a number ("int") or text, reporting misuse of text."""
    # SEMANTICS-OPEN: Q21
    if isinstance(e, ex.Text):
        return "text"
    if isinstance(e, ex.Attr):
        return "int" if isinstance(itype.attributes[e.name], IntAttribute) else "text"
    if isinstance(e, ex.Neg | ex.Not):
        if _filter_kind(e.operand, itype, loc, issues) == "text":
            issues.append(Issue(loc, "text cannot be negated"))
        return "int"
    if isinstance(e, ex.Call):
        for a in e.args:
            if _filter_kind(a, itype, loc, issues) == "text":
                issues.append(Issue(loc, f"'{e.func}' takes numbers, not text"))
        return "int"
    if not isinstance(e, ex.Binary):
        return "int"
    left = _filter_kind(e.left, itype, loc, issues)
    right = _filter_kind(e.right, itype, loc, issues)
    if e.op in ex.COMPARISONS and (left == "text" or right == "text"):
        if left != right:
            issues.append(Issue(loc, f"'{e.op}' cannot compare text with a number"))
            return "int"
        pairs = ((e.left, e.right), (e.right, e.left))
        literal_checked = False
        for attr, other in pairs:
            decl = itype.attributes.get(attr.name) if isinstance(attr, ex.Attr) else None
            if isinstance(decl, EnumAttribute) and isinstance(other, ex.Text):
                literal_checked = True
                if other.value not in decl.values:
                    issues.append(
                        Issue(loc, f"'{other.value}' is not a value of '{attr.name}'")  # type: ignore[union-attr]
                    )
        if e.op in ex.ORDERINGS and not literal_checked:
            issues.append(
                Issue(
                    loc, f"'{e.op}' orders numbers, or an enum attribute against one of its values"
                )
            )
        return "int"
    if left == "text" or right == "text":
        issues.append(Issue(loc, f"'{e.op}' takes numbers, not text"))
    return "int"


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
