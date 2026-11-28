"""Loading a diagram: field validation by the models, then the structural rules that relate fields.

Every problem is reported with a location such as ``nodes[2].max`` and a plain sentence, and all
problems found are reported together.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from mekhane.schema.diagram import (
    DIAGRAM_ITEM_FIELDS,
    FIREABLE_KINDS,
    ITEM_FIELDS,
    RESERVED_WORDS,
    TEXT_MAX,
    Attribute,
    Connection,
    DelayNode,
    Diagram,
    EnumAttribute,
    GateNode,
    IntAttribute,
    ItemType,
    Leg,
    Node,
    PoolNode,
    ResourceConnection,
    TraderNode,
    TriggerConnection,
)

_TAGS = frozenset(
    {
        "pool",
        "source",
        "drain",
        "converter",
        "gate",
        "delay",
        "trader",
        "register",
        "end",
        "assertion",
        "resource",
        "trigger",
        "activator",
        "click",
        "set",
    }
)


@dataclass(frozen=True)
class Issue:
    loc: str
    msg: str

    def to_json(self) -> dict[str, str]:
        return {"loc": self.loc, "msg": self.msg}


class DiagramError(ValueError):
    """The diagram is not valid. ``issues`` lists every problem found."""

    def __init__(self, issues: Sequence[Issue]) -> None:
        self.issues = list(issues)
        super().__init__("; ".join(f"{i.loc}: {i.msg}" for i in self.issues))


# Discriminator tags that follow a named entry rather than a list index: the kind of a declared
# type, the type of an attribute, and the form of a pool's initial contents.
_TAGS_AFTER = {
    "types": ("item", "fungible"),
    "attributes": ("int", "enum", "string"),
    "initial": ("count", "listed"),
}


def format_loc(loc: Sequence[int | str]) -> str:
    """Turn a pydantic location into ``nodes[2].max``, dropping discriminator tags."""
    out = ""
    kept: list[int | str] = []
    for part in loc:
        if isinstance(part, int):
            out += f"[{part}]"
            kept.append(part)
            continue
        if kept and isinstance(kept[-1], int) and part in _TAGS:
            kept.append("")  # the tag of a node, a connection or an input
            continue
        if len(kept) >= 2 and part in _TAGS_AFTER.get(str(kept[-2]), ()):
            continue
        out += f".{part}" if out else part
        kept.append(part)
    return out


def issues_from_validation_error(error: ValidationError, prefix: str = "") -> list[Issue]:
    issues = []
    for e in error.errors():
        loc = format_loc(e["loc"])
        if prefix:
            loc = f"{prefix}.{loc}" if loc else prefix
        issues.append(Issue(loc or "(diagram)", str(e["msg"])))
    return issues


def parse_diagram(data: Mapping[str, Any] | Diagram) -> Diagram:
    """Validate diagram data against the schema and the structural rules. Raises `DiagramError`."""
    if isinstance(data, Diagram):
        diagram = data
    else:
        try:
            diagram = Diagram.model_validate(data)
        except ValidationError as e:
            raise DiagramError(issues_from_validation_error(e)) from None
    issues = structural_issues(diagram)
    if issues:
        raise DiagramError(issues)
    return diagram


def _node_loc(diagram: Diagram, node_id: str, field: str | None = None) -> str:
    for i, n in enumerate(diagram.nodes):
        if n.id == node_id:
            return f"nodes[{i}]" + (f".{field}" if field else "")
    return node_id


def structural_issues(diagram: Diagram) -> list[Issue]:
    issues: list[Issue] = []
    nodes: dict[str, Node] = {}
    seen: dict[str, str] = {}

    def claim_id(ident: str, loc: str) -> None:
        if ident in seen:
            issues.append(Issue(loc, f"id '{ident}' is already used at {seen[ident]}"))
        else:
            seen[ident] = loc
        if ident in RESERVED_WORDS:
            issues.append(Issue(loc, f"'{ident}' is a word of the expression language"))

    for i, n in enumerate(diagram.nodes):
        claim_id(n.id, f"nodes[{i}].id")
        nodes.setdefault(n.id, n)
    for i, c in enumerate(diagram.connections):
        claim_id(c.id, f"connections[{i}].id")
    for name in sorted(diagram.params):
        claim_id(name, f"params.{name}")

    resource_out: dict[str, list[ResourceConnection]] = {}
    resource_in: dict[str, list[ResourceConnection]] = {}
    for i, c in enumerate(diagram.connections):
        loc = f"connections[{i}]"
        origin = nodes.get(c.from_)
        target = nodes.get(c.to)
        if origin is None:
            issues.append(Issue(f"{loc}.from", f"no node has id '{c.from_}'"))
        if target is None:
            issues.append(Issue(f"{loc}.to", f"no node has id '{c.to}'"))
        if origin is None or target is None:
            continue
        issues.extend(_connection_kind_issues(c, origin, target, loc))
        if isinstance(c, ResourceConnection):
            resource_out.setdefault(c.from_, []).append(c)
            resource_in.setdefault(c.to, []).append(c)

    for n in diagram.nodes:
        if isinstance(n, PoolNode) and n.max is not None and n.initial_total() > n.max:
            issues.append(
                Issue(_node_loc(diagram, n.id, "initial"), "the initial amount exceeds 'max'")
            )
        elif isinstance(n, DelayNode):
            # SEMANTICS-OPEN: Q9
            outs = resource_out.get(n.id, [])
            if len(outs) != 1:
                issues.append(
                    Issue(
                        _node_loc(diagram, n.id),
                        f"a delay needs exactly one outgoing resource connection, not {len(outs)}",
                    )
                )
            else:
                for c in resource_in.get(n.id, []):
                    if c.type != outs[0].type:
                        issues.append(
                            Issue(
                                f"connections[{[x.id for x in diagram.connections].index(c.id)}].type",
                                f"carries '{c.type}' into delay '{n.id}', "
                                f"whose outgoing connection carries '{outs[0].type}'",
                            )
                        )
        elif isinstance(n, GateNode):
            # SEMANTICS-OPEN: Q10. All of a gate's resource connections carry one type.
            types = sorted({c.type for c in resource_in.get(n.id, []) + resource_out.get(n.id, [])})
            if len(types) > 1:
                issues.append(
                    Issue(
                        _node_loc(diagram, n.id),
                        f"a gate's connections must carry one type; found {', '.join(types)}",
                    )
                )
        elif isinstance(n, TraderNode):
            for j, leg in enumerate(n.legs):
                for field, end in (("from", leg.from_), ("to", leg.to)):
                    if not isinstance(nodes.get(end), PoolNode):
                        issues.append(
                            Issue(
                                _node_loc(diagram, n.id, f"legs[{j}].{field}"),
                                f"a trader leg must start and end at a pool; '{end}' is not a pool",
                            )
                        )

    issues.extend(_gate_cycle_issues(diagram, nodes, resource_out))
    issues.extend(_item_issues(diagram, nodes))
    return issues


def _value_issue(decl: Attribute, value: object) -> str | None:
    """Why ``value`` is not a value of the attribute, or None when it is one (16.1)."""
    if isinstance(decl, IntAttribute):
        return None if isinstance(value, int) else "needs an integer"
    if not isinstance(value, str):
        return "needs text"
    if isinstance(decl, EnumAttribute):
        return None if value in decl.values else f"'{value}' is not one of its values"
    return None if len(value) <= TEXT_MAX else f"holds more than {TEXT_MAX} characters"


def _selection_issues(
    diagram: Diagram, c: ResourceConnection | Leg, loc: str, origin_is_pool: bool
) -> list[Issue]:
    """`filter`, `order` and `set` on one connection or trader leg (semantics 16.13)."""
    issues: list[Issue] = []
    if diagram.schema_version == "0.1":
        for name in ITEM_FIELDS:
            if name in c.model_fields_set:
                issues.append(Issue(f"{loc}.{name}", f"'{name}' needs schema_version 0.2"))
        return issues
    itype = diagram.item_type(c.type)
    selecting = [
        name for name, used in (("filter", c.filter is not None), ("order", bool(c.order))) if used
    ]
    for name in selecting:
        # SEMANTICS-OPEN: D16 is signed off; filters on gate outputs are left for later (16.17).
        if not origin_is_pool:
            issues.append(
                Issue(f"{loc}.{name}", f"'{name}' needs a connection that starts at a pool")
            )
        if itype is None:
            issues.append(
                Issue(f"{loc}.{name}", f"'{name}' needs an item type; '{c.type}' is fungible")
            )
    if c.set and itype is None:
        issues.append(Issue(f"{loc}.set", f"'set' needs an item type; '{c.type}' is fungible"))
    if itype is None:
        return issues
    for j, key in enumerate(c.order):
        if key.by not in itype.attributes:
            issues.append(Issue(f"{loc}.order[{j}].by", f"'{c.type}' has no attribute '{key.by}'"))
    for name in sorted(c.set):
        decl = itype.attributes.get(name)
        if decl is None:
            issues.append(Issue(f"{loc}.set.{name}", f"'{c.type}' has no attribute '{name}'"))
        elif not isinstance(decl, IntAttribute):
            # An int attribute is set to an expression, which the compiler checks.
            problem = _value_issue(decl, c.set[name])
            if problem is not None:
                issues.append(Issue(f"{loc}.set.{name}", f"attribute '{name}' {problem}"))
    return issues


def _initial_item_issues(
    diagram: Diagram, pool: PoolNode, loc: str, seen: dict[str, str]
) -> list[Issue]:
    """A pool's initial item lists (semantics 16.4, 16.13)."""
    issues: list[Issue] = []
    for rtype in sorted(pool.initial):
        listed = pool.initial[rtype]
        if isinstance(listed, int):
            continue
        here = f"{loc}.initial.{rtype}"
        if diagram.schema_version == "0.1":
            issues.append(Issue(here, "an initial item list needs schema_version 0.2"))
            continue
        itype: ItemType | None = diagram.item_type(rtype)
        if itype is None:
            issues.append(
                Issue(here, f"an initial item list needs an item type; '{rtype}' is fungible")
            )
            continue
        for j, item in enumerate(listed):
            if item.id in seen:
                issues.append(
                    Issue(
                        f"{here}[{j}].id", f"item id '{item.id}' is already used at {seen[item.id]}"
                    )
                )
            else:
                seen[item.id] = f"{here}[{j}].id"
            for name in sorted(item.attrs):
                decl = itype.attributes.get(name)
                if decl is None:
                    issues.append(
                        Issue(f"{here}[{j}].attrs.{name}", f"'{rtype}' has no attribute '{name}'")
                    )
                    continue
                problem = _value_issue(decl, item.attrs[name])
                if problem is not None:
                    issues.append(
                        Issue(f"{here}[{j}].attrs.{name}", f"attribute '{name}' {problem}")
                    )
    return issues


def _item_issues(diagram: Diagram, nodes: dict[str, Node]) -> list[Issue]:
    """The rules of semantics 16.13 that need no expression parser."""
    issues: list[Issue] = []
    if diagram.schema_version == "0.1":
        for name in DIAGRAM_ITEM_FIELDS:
            if name in diagram.model_fields_set:
                issues.append(Issue(name, f"'{name}' needs schema_version 0.2"))
    for i, c in enumerate(diagram.connections):
        if isinstance(c, ResourceConnection):
            origin_is_pool = isinstance(nodes.get(c.from_), PoolNode)
            issues.extend(_selection_issues(diagram, c, f"connections[{i}]", origin_is_pool))
    seen_items: dict[str, str] = {}
    for i, n in enumerate(diagram.nodes):
        if isinstance(n, TraderNode):
            for j, leg in enumerate(n.legs):
                # A leg starts at a pool, or is rejected for that above.
                issues.extend(_selection_issues(diagram, leg, f"nodes[{i}].legs[{j}]", True))
        elif isinstance(n, PoolNode):
            issues.extend(_initial_item_issues(diagram, n, f"nodes[{i}]", seen_items))
    return issues


def _connection_kind_issues(c: Connection, origin: Node, target: Node, loc: str) -> list[Issue]:
    issues: list[Issue] = []
    if isinstance(c, ResourceConnection):
        # SEMANTICS-OPEN: Q11, Q12
        if origin.kind in ("drain", "trader", "register", "end", "assertion"):
            issues.append(
                Issue(f"{loc}.from", f"a resource connection cannot start at a {origin.kind}")
            )
        if target.kind in ("source", "trader", "register", "end", "assertion"):
            issues.append(
                Issue(f"{loc}.to", f"a resource connection cannot end at a {target.kind}")
            )
    elif isinstance(c, TriggerConnection):
        if origin.kind not in FIREABLE_KINDS:
            issues.append(Issue(f"{loc}.from", f"a {origin.kind} never fires, so cannot trigger"))
        elif origin.kind == "gate":
            # SEMANTICS-OPEN: Q10. Section 13 reserves gates with trigger outputs.
            issues.append(Issue(f"{loc}.from", "triggers out of gates are not in schema 0.1"))
        if target.kind not in FIREABLE_KINDS:
            issues.append(Issue(f"{loc}.to", f"a {target.kind} cannot be triggered"))
        elif target.kind == "delay":
            # SEMANTICS-OPEN: Q9
            issues.append(Issue(f"{loc}.to", "a delay is active only when a unit is due"))
    elif target.kind not in FIREABLE_KINDS:
        issues.append(Issue(f"{loc}.to", f"a {target.kind} never fires, so cannot be activated"))
    return issues


def _gate_cycle_issues(
    diagram: Diagram, nodes: dict[str, Node], resource_out: dict[str, list[ResourceConnection]]
) -> list[Issue]:
    # SEMANTICS-OPEN: Q10. Units pass through gates instantly, so a cycle of gates never ends.
    gates = sorted(n.id for n in diagram.nodes if isinstance(n, GateNode))
    succ = {
        g: sorted({c.to for c in resource_out.get(g, []) if isinstance(nodes.get(c.to), GateNode)})
        for g in gates
    }
    colour: dict[str, int] = {}
    reported: list[Issue] = []

    def visit(g: str, path: list[str]) -> None:
        colour[g] = 1
        for h in succ[g]:
            if colour.get(h) == 1:
                cycle = [*path[path.index(h) :], h]
                reported.append(
                    Issue(_node_loc(diagram, h), "gates form a cycle: " + " -> ".join(cycle))
                )
            elif h not in colour:
                visit(h, [*path, h])
        colour[g] = 2

    for g in gates:
        if g not in colour:
            visit(g, [g])
    return reported
