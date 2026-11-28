"""One simulation step (semantics section 8) and the initial state (sections 6.8 and 11).

`step()` is pure: no I/O, no globals, no clock, no `random`. Every random draw comes from
`mekhane.semantics.draw`. Working data lives in a `_Step` object created for one call and dropped
after it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import TypeAdapter, ValidationError

from mekhane.schema.diagram import Diagram, GateNode, Leg, Node, PoolNode, RegisterNode
from mekhane.schema.state import ClickInput, DelayEntry, Input, ItemRecord, SetInput, State
from mekhane.semantics import expr as ex
from mekhane.semantics.compile import AttrValue, CompiledDiagram, OrderSpec, compile_diagram
from mekhane.semantics.draw import shuffled, uniform

Event = dict[str, Any]
Rate = int | Literal["all"]
Unlimited = None

_INPUTS: TypeAdapter[list[ClickInput | SetInput]] = TypeAdapter(list[Input])

GROUPS = ("pull-all", "pull-any", "push-all", "push-any")


class InputError(ValueError):
    """An input action or a state does not fit the diagram (Q17)."""


def _least(*values: int | None) -> int:
    return min(v for v in values if v is not None)


def resolution_group(node: Node) -> str:
    """The group of semantics 8.2: sources and delays push, drains pull, converters and traders are
    pull-all, pools and gates follow their mode and how."""
    kind = node.kind
    if kind in ("converter", "trader"):
        return "pull-all"
    if kind in ("source", "delay"):
        mode = "push"
    elif kind == "drain":
        mode = "pull"
    else:
        mode = node.mode  # type: ignore[union-attr]
    return f"{mode}-{node.how}"  # type: ignore[union-attr]


def _normalise(
    amounts: Mapping[str, Mapping[str, int]], pools: Sequence[str]
) -> dict[str, dict[str, int]]:
    # SEMANTICS-OPEN: Q18
    return {p: {t: a for t, a in sorted(amounts.get(p, {}).items()) if a != 0} for p in pools}


def _violation(step: int, source: str, message: str) -> Event:
    return {"kind": "violation", "step": step, "source": source, "message": message}


@dataclass
class _Move:
    """One planned movement along a connection or trader leg. ``key`` names its `flow` event.
    ``ids`` is filled in for an item type whose items are already known."""

    key: str
    origin: str
    target: str
    rtype: str
    amount: int
    ids: list[str] | None = None


@dataclass
class _Flow:
    """What a connection moved in this step: one `flow` event (Q2)."""

    origin: str
    target: str
    rtype: str
    amount: int
    ids: list[str] | None
    set: dict[str, AttrValue] | None


@dataclass
class _Item:
    """A working copy of an item that moved or was created in this step."""

    type: str
    attrs: dict[str, AttrValue]


def _queued(delays: Mapping[str, Sequence[DelayEntry]]) -> dict[str, list[str]]:
    """For each delay that holds items, their ids in queue order (semantics 16.11)."""
    out: dict[str, list[str]] = {}
    for d in sorted(delays):
        ids = [i for entry in delays[d] if len(entry) == 3 for i in entry[2]]
        if ids:
            out[d] = ids
    return out


def _state_event(
    cd: CompiledDiagram,
    step: int,
    amounts: Mapping[str, Mapping[str, int]],
    registers: Mapping[str, int],
    held: Mapping[str, Mapping[str, Sequence[str]]],
    delays: Mapping[str, Sequence[DelayEntry]],
    items: Mapping[str, ItemRecord] | None = None,
) -> Event:
    event: Event = {"kind": "state", "step": step, "amounts": amounts, "registers": registers}
    if cd.item_types:
        # SEMANTICS-OPEN: Q26. Every state event of a tracked run lists every item's position (D18).
        event["held"] = {p: {t: list(ids) for t, ids in row.items()} for p, row in held.items()}
        event["queued"] = _queued(delays)
        if items is not None:
            event["items"] = {i: record.to_json() for i, record in items.items()}
    return event


def _compute_registers(
    cd: CompiledDiagram,
    amounts: Mapping[str, Mapping[str, int]],
    registers: Mapping[str, int],
    step: int,
    seed: int,
) -> tuple[dict[str, int], list[tuple[str, str]]]:
    """Computed registers in dependency order over ``amounts`` (Q8). Interactive values are kept."""
    values = {r: registers[r] for r in cd.interactive_registers}
    for r in cd.computed_registers:
        values.setdefault(r, 0)
    faults: list[tuple[str, str]] = []
    for r in cd.computed_registers:
        env = ex.Env(amounts, values, cd.params, step, seed)
        values[r] = ex.evaluate(cd.register_exprs[r], env)
        faults.extend((r, m) for m in env.faults)
    return dict(sorted(values.items())), faults


def initial_state(
    diagram: Mapping[str, Any] | Diagram | CompiledDiagram,
    seed: int = 0,
    params: Mapping[str, int] | None = None,
    items: str | None = None,
) -> tuple[State, list[Event]]:
    """The state before step 0, and the events of step -1: violations raised while computing the
    initial registers (Q15), then the initial ``state`` event."""
    cd = compile_diagram(diagram, params, items)
    raw: dict[str, dict[str, int]] = {}
    records: dict[str, ItemRecord] = {}
    held: dict[str, dict[str, tuple[str, ...]]] = {}
    for p in cd.pools:
        node = cd.nodes[p]
        assert isinstance(node, PoolNode)
        raw[p] = {t: node.initial_count(t) for t in node.initial}
        row: dict[str, tuple[str, ...]] = {}
        for t in sorted(node.initial):
            info = cd.item_types.get(t)
            if info is None:
                continue  # a fungible type, or a counted run (16.12)
            listed = node.initial[t]
            ids: list[str] = []
            if isinstance(listed, int):
                for k in range(listed):
                    ids.append(f"{p}~{t}~{k}")  # D15
                    records[ids[-1]] = ItemRecord.model_construct(type=t, attrs=dict(info.defaults))
            else:
                for item in listed:
                    ids.append(item.id)
                    records[item.id] = ItemRecord.model_construct(
                        type=t, attrs={**info.defaults, **item.attrs}
                    )
            if ids:
                row[t] = tuple(sorted(ids))  # the initial pool order is ascending id (D9)
        if row:
            held[p] = row
    records = dict(sorted(records.items()))
    amounts = _normalise(raw, cd.pools)
    interactive: dict[str, int] = {}
    for r in cd.interactive_registers:
        node = cd.nodes[r]
        assert isinstance(node, RegisterNode) and node.initial is not None
        interactive[r] = node.initial
    registers, faults = _compute_registers(cd, amounts, interactive, 0, seed)
    # SEMANTICS-OPEN: Q15
    events = [_violation(-1, s, m) for s, m in sorted(faults, key=lambda f: f[0])]
    events.append(_state_event(cd, -1, amounts, registers, held, {}, records))
    state = State(
        step=0,
        seed=seed,
        amounts=amounts,
        registers=registers,
        triggered=(),
        delays={},
        gate_counters={},
        ended=False,
        items=records,
        held=held,
    )
    return state, events


def step(
    diagram: Mapping[str, Any] | Diagram | CompiledDiagram,
    state: State | Mapping[str, Any],
    inputs: Sequence[ClickInput | SetInput | Mapping[str, Any]] = (),
) -> tuple[State, list[Event]]:
    """Apply one step: ``step(diagram, state, inputs) -> (state', events)`` (semantics section 4)."""
    cd = compile_diagram(diagram)
    st = state if isinstance(state, State) else State.model_validate(state)
    _check_state(cd, st)
    actions = _parse_inputs(inputs)
    return _Step(cd, st, actions).run()


def _parse_inputs(
    inputs: Sequence[ClickInput | SetInput | Mapping[str, Any]],
) -> list[ClickInput | SetInput]:
    out: list[ClickInput | SetInput] = []
    for a in inputs:
        if isinstance(a, ClickInput | SetInput):
            out.append(a)
        else:
            try:
                out.extend(_INPUTS.validate_python([a]))
            except ValidationError as e:
                raise InputError(f"invalid input {dict(a)!r}: {e.errors()[0]['msg']}") from None
    return out


def _check_state(cd: CompiledDiagram, st: State) -> None:
    # SEMANTICS-OPEN: Q17
    if st.ended:
        raise InputError("the run has ended; step() cannot be applied to an ended state")
    if sorted(st.amounts) != list(cd.pools):
        raise InputError("the state's amounts do not list exactly the diagram's pools")
    registers = sorted([*cd.computed_registers, *cd.interactive_registers])
    if sorted(st.registers) != registers:
        raise InputError("the state's registers do not list exactly the diagram's registers")
    for d in st.delays:
        if cd.nodes.get(d) is None or cd.kind(d) != "delay":
            raise InputError(f"the state holds a delay queue for '{d}', which is not a delay")
    for g in st.gate_counters:
        if cd.nodes.get(g) is None or cd.kind(g) != "gate":
            raise InputError(f"the state holds a gate counter for '{g}', which is not a gate")
    for n in st.triggered:
        if n not in cd.fireable:
            raise InputError(f"the state lists '{n}' as triggered, but it cannot fire")
    for p in cd.pools:
        for t in cd.item_types:
            listed = st.held.get(p, {}).get(t, ())
            if len(listed) != st.amounts[p].get(t, 0):
                raise InputError(f"the state's items in '{p}' do not match its amount of '{t}'")
            for i in listed:
                if i not in st.items:
                    raise InputError(f"the state holds no record for item '{i}' in '{p}'")


class _Step:
    def __init__(
        self, cd: CompiledDiagram, st: State, actions: list[ClickInput | SetInput]
    ) -> None:
        self.cd = cd
        self.st = st
        self.t = st.step
        self.seed = st.seed
        self.amounts0 = st.amounts
        self.totals0 = {p: sum(v.values()) for p, v in st.amounts.items()}
        self.registers0 = dict(st.registers)
        self.clicked: dict[str, bool] = {}
        self.violations: list[tuple[str, str]] = []
        self._apply_inputs(actions)

        self.rates: dict[str, Rate] = {}
        self.leg_rates: dict[str, tuple[Rate, Rate]] = {}
        self.due: dict[str, int] = {
            d: sum(e[1] for e in q if e[0] <= self.t) for d, q in sorted(st.delays.items())
        }
        self.out_claims: dict[tuple[str, str], int] = {}
        self.in_claims: dict[str, int] = {}
        self.arrivals: dict[str, dict[str, int]] = {}
        self.delay_in: dict[str, int] = {}
        self.delay_out: dict[str, int] = {}
        self.moved: dict[str, bool] = {}
        self.flows: dict[str, _Flow] = {}
        self.losses: dict[tuple[str, str], tuple[int, list[str] | None]] = {}

        # Items (semantics section 16). All of this stays empty when no type is tracked.
        self.item_types = cd.item_types
        self.items0 = st.items
        self.held0 = st.held
        self.due_ids: dict[str, list[str]] = {
            d: [i for e in q if e[0] <= self.t and len(e) == 3 for i in e[2]]
            for d, q in sorted(st.delays.items())
        }
        self.cands: dict[str, Sequence[str]] = {}  # per connection: its candidates at the start
        self.taken: set[str] = set()  # ids claimed out of pools; used for membership only
        self.left: dict[str, bool] = {}  # pools an item left
        self.set_values: dict[str, dict[str, AttrValue]] = {}
        self.work: dict[str, _Item] = {}  # items that moved or were created, as they will be
        self.gone: dict[str, bool] = {}  # items destroyed
        self.carry: dict[str, str] = {}  # one-to-one converter: the item passing through it
        self.arrived: dict[str, dict[str, list[str]]] = {}
        self.delay_ids_in: dict[str, list[str]] = {}
        self.gate_pos: dict[str, int] = dict(st.gate_counters)
        self.gate_draws: dict[str, int] = {}
        self.gate_overfull: dict[str, bool] = {}
        self.fired: dict[str, bool] = {}

    # --- phase 1: inputs -------------------------------------------------------------------------

    def _apply_inputs(self, actions: list[ClickInput | SetInput]) -> None:
        # SEMANTICS-OPEN: Q7, Q17
        for a in actions:
            if isinstance(a, SetInput):
                if a.register_ not in self.cd.interactive_registers:
                    raise InputError(
                        f"'set' needs an interactive register; '{a.register_}' is not one"
                    )
                self.registers0[a.register_] = a.value
            else:
                node = self.cd.nodes.get(a.node)
                if (
                    node is None
                    or a.node not in self.cd.fireable
                    or getattr(node, "activation", None) != "interactive"
                ):
                    raise InputError(f"'click' needs an interactive node; '{a.node}' is not one")
                self.clicked[a.node] = True

    def env0(self) -> ex.Env:
        """The start-of-step state, after `set` inputs (Q7)."""
        return ex.Env(self.amounts0, self.registers0, self.cd.params, self.t, self.seed)

    def eval0(self, e: ex.Expr, source: str, draw_key: str = "") -> int:
        env = self.env0()
        value = ex.evaluate(e, env, draw_key)
        self.violations.extend((source, m) for m in env.faults)
        return value

    # --- the step ----------------------------------------------------------------------------------

    def run(self) -> tuple[State, list[Event]]:
        active = self._active_set()
        self._evaluate_rates()
        self._evaluate_selections()
        for node_id in self._resolution_order(active):
            self._fire(node_id)
        return self._commit_and_post()

    # --- phase 2: active set -----------------------------------------------------------------------

    def _active_set(self) -> list[str]:
        triggered = set(self.st.triggered)
        active: list[str] = []
        for nid in self.cd.fireable:
            node = self.cd.nodes[nid]
            activation = getattr(node, "activation", "passive")
            is_active = (
                activation == "automatic"
                or (activation == "start" and self.t == 0)
                or (activation == "interactive" and self.clicked.get(nid, False))
                or nid in triggered
                or (node.kind == "delay" and self.due.get(nid, 0) > 0)
            )
            if is_active and self._enabled(nid):
                active.append(nid)
        return active

    def _enabled(self, nid: str) -> bool:
        # A triggered node that is disabled does not fire; the trigger is not carried over (D2).
        enabled = True
        for a in self.cd.activators_to.get(nid, ()):
            # SEMANTICS-OPEN: Q19. A fault gives 0, which disables the node.
            if self.eval0(self.cd.conditions[a.id], a.id) == 0:
                enabled = False
        return enabled

    # --- phase 3: rates ----------------------------------------------------------------------------

    def _evaluate_rates(self) -> None:
        for c in self.cd.resource:
            e = self.cd.rates[c.id]
            if isinstance(e, ex.All):
                self.rates[c.id] = "all"
            else:
                # A negative rate is treated as 0 (D8).
                self.rates[c.id] = max(0, self.eval0(e, c.id, f"rate:{c.id}"))
        for tid in self.cd.traders:
            # SEMANTICS-OPEN: Q12. Leg rates follow the connection rates.
            pair: list[Rate] = []
            for e in self.cd.legs[tid]:
                pair.append("all" if isinstance(e, ex.All) else max(0, self.eval0(e, tid)))
            self.leg_rates[tid] = (pair[0], pair[1])

    def _evaluate_selections(self) -> None:
        """Filters, then `set` values, after the rates (semantics 16.5, 16.7)."""
        cd = self.cd
        # SEMANTICS-OPEN: Q22. A filter is evaluated for every item its origin holds, whether or
        # not the connection is used. Only a filter that can fault is visibly affected by that, so
        # the others are left until a node asks for their candidates.
        for key in cd.eager_filters:
            origin, rtype = cd.selection_ends[key]
            self._candidates(key, origin, rtype)
        for key in cd.selection_keys:
            values: dict[str, AttrValue] = dict(cd.set_literals.get(key, {}))
            for name, e in cd.set_exprs.get(key, ()):
                env = self.env0()
                values[name] = ex.evaluate(e, env)
                source = cd.selection_source[key]
                self.violations.extend((source, f"set {name}: {m}") for m in env.faults)
            if values:
                self.set_values[key] = dict(sorted(values.items()))

    def _sort_key(self, spec: OrderSpec) -> Callable[[str], AttrValue]:
        if spec.values is not None:
            position = {v: n for n, v in enumerate(spec.values)}
            return lambda i: position[str(self.items0[i].attrs[spec.attr])]
        return lambda i: self.items0[i].attrs[spec.attr]

    def _candidates(self, key: str, origin: str, rtype: str) -> Sequence[str]:
        """The items a connection may take, in the order it takes them, before any claim of this
        step: held by its origin at the start, matching its filter, sorted by its `order` (16.5)."""
        found = self.cands.get(key)
        if found is not None:
            return found
        ids: Sequence[str] = self.held0.get(origin, {}).get(rtype, ())
        f = self.cd.filters.get(key)
        if f is not None:
            env = self.env0()
            kept: list[str] = []
            for i in ids:
                env.item = self.items0[i].attrs
                if ex.evaluate(f, env) != 0:
                    kept.append(i)
            if env.faults:
                # SEMANTICS-OPEN: Q22. One violation per connection per step, however many items.
                self.violations.append((self.cd.selection_source[key], f"filter: {env.faults[0]}"))
            ids = kept
        specs = self.cd.orders.get(key)
        if specs:
            ordered = list(ids)
            # Stable sorts from the last key to the first leave ties in pool order (D10).
            for spec in reversed(specs):
                ordered.sort(key=self._sort_key(spec), reverse=spec.desc)
            ids = ordered
        self.cands[key] = ids
        return ids

    def _free(self, key: str, origin: str, rtype: str) -> list[str]:
        return [i for i in self._candidates(key, origin, rtype) if i not in self.taken]

    def _working(self, item: str) -> _Item:
        w = self.work.get(item)
        if w is None:
            record = self.items0[item]
            w = self.work[item] = _Item(record.type, dict(record.attrs))
        return w

    def _create(self, key: str, rtype: str, amount: int) -> list[str]:
        """New items, named `<connection>~<step>~<k>`, with the type's defaults (D15, 16.8)."""
        defaults = self.item_types[rtype].defaults
        ids = [f"{key}~{self.t}~{k}" for k in range(amount)]
        for i in ids:
            self.work[i] = _Item(rtype, dict(defaults))
        return ids

    def _retype(self, item: str, rtype: str) -> None:
        """Give an item passing through a one-to-one converter its new type (D13, 16.8)."""
        # SEMANTICS-OPEN: Q25. An attribute is kept when the new type declares the same name and
        # attribute type and, for an enum, the value; the rest take the new type's defaults.
        w = self._working(item)
        old = self.item_types[w.type].attributes
        new = self.item_types[rtype]
        attrs: dict[str, AttrValue] = {}
        for name, decl in new.attributes.items():
            before = old.get(name)
            value = w.attrs.get(name)
            keep = (
                before is not None
                and value is not None
                and before.type == decl.type
                and (decl.type != "enum" or value in decl.values)
            )
            attrs[name] = value if keep and value is not None else new.defaults[name]
        w.type = rtype
        w.attrs = attrs

    # --- phase 4: resolution -----------------------------------------------------------------------

    def _resolution_order(self, active: list[str]) -> list[str]:
        mode = self.cd.diagram.resolution
        if mode == "shuffled":
            # SEMANTICS-OPEN: Q14
            return shuffled(active, self.seed, self.t, "order:all")
        groups: dict[str, list[str]] = {g: [] for g in GROUPS}
        for nid in active:
            groups[resolution_group(self.cd.nodes[nid])].append(nid)
        order: list[str] = []
        for g in GROUPS:
            if mode == "mm":
                order.extend(shuffled(groups[g], self.seed, self.t, f"order:{g}"))
            else:
                order.extend(sorted(groups[g]))
        return order

    def available(self, origin: str, rtype: str, operator: str, key: str) -> int | None:
        kind = self.cd.kind(origin)
        if kind == "source":
            return Unlimited
        if kind == "pool":
            if rtype in self.item_types:
                # For an item type, the number of the connection's candidates (16.5).
                return len(self._free(key, origin, rtype))
            return self.amounts0[origin].get(rtype, 0) - self.out_claims.get((origin, rtype), 0)
        if kind == "delay" and operator == origin:
            return self.due.get(origin, 0) - self.delay_out.get(origin, 0)
        # SEMANTICS-OPEN: Q9, Q11. Gates, converters and delays hold nothing another node can pull.
        return 0

    def room(self, target: str) -> int | None:
        kind = self.cd.kind(target)
        if kind == "pool":
            cap = self.cd.pool_max(target)
            if cap is None:
                return Unlimited
            # Departures do not free room in the same step (D3).
            return cap - self.totals0[target] - self.in_claims.get(target, 0)
        if kind == "converter":
            # SEMANTICS-OPEN: Q11
            return 0
        return Unlimited  # drains, gates and delays

    def requested(self, rate: Rate, available: int | None) -> int:
        if rate == "all":
            assert available is not None, "'all' out of an unlimited origin is rejected at compile"
            return available
        return rate

    def _record_flow(
        self,
        conn: str,
        origin: str,
        target: str,
        rtype: str,
        amount: int,
        ids: list[str] | None,
        values: dict[str, AttrValue] | None,
    ) -> None:
        # SEMANTICS-OPEN: Q2. One flow event per connection per step, at its first movement.
        f = self.flows.get(conn)
        if f is None:
            listed = list(ids) if ids is not None else None
            self.flows[conn] = _Flow(origin, target, rtype, amount, listed, values)
        else:
            f.amount += amount
            if f.ids is not None and ids is not None:
                f.ids.extend(ids)

    def _claim(
        self,
        conn: str,
        origin: str,
        target: str,
        rtype: str,
        amount: int,
        ids: list[str] | None = None,
    ) -> None:
        """Move ``amount`` along a connection: reserve it at the origin and deliver it.

        For an item type the items are ``ids`` when the caller chose them, otherwise the
        connection's first candidates (16.5), the delay's next due items, or new items (16.8).
        """
        if amount <= 0:
            return
        kind = self.cd.kind(origin)
        values = self.set_values.get(conn)
        if rtype in self.item_types:
            if kind == "pool":
                if ids is None:
                    ids = self._free(conn, origin, rtype)[:amount]
                self.taken.update(ids)
                self.left[origin] = True
            elif kind == "delay":
                start = self.delay_out.get(origin, 0)
                ids = self.due_ids[origin][start : start + amount]
            elif ids is None:
                ids = self._create(conn, rtype, amount)
            if values:
                for i in ids:
                    self._working(i).attrs.update(values)
            if kind in ("source", "converter"):
                # The flow that creates items, or carries one out of a one-to-one converter,
                # describes them in full (16.11). They share one set of values: new items are
                # alike, and a one-to-one converter passes a single item.
                values = dict(sorted(self.work[ids[0]].attrs.items()))
        self._record_flow(conn, origin, target, rtype, amount, ids, values)
        if kind == "pool":
            key = (origin, rtype)
            self.out_claims[key] = self.out_claims.get(key, 0) + amount
        elif kind == "delay":
            self.delay_out[origin] = self.delay_out.get(origin, 0) + amount
        self._deliver(target, rtype, amount, ids)

    def _deliver(self, target: str, rtype: str, amount: int, ids: list[str] | None) -> None:
        kind = self.cd.kind(target)
        if kind == "pool":
            self.in_claims[target] = self.in_claims.get(target, 0) + amount
            arrived = self.arrivals.setdefault(target, {})
            arrived[rtype] = arrived.get(rtype, 0) + amount
            if ids is not None:
                self.arrived.setdefault(target, {}).setdefault(rtype, []).extend(ids)
        elif kind == "delay":
            self.delay_in[target] = self.delay_in.get(target, 0) + amount
            if ids is not None:
                self.delay_ids_in.setdefault(target, []).extend(ids)
        elif kind == "gate":
            self._distribute(target, rtype, amount, ids)
        elif ids is not None:
            if kind == "converter" and target in self.cd.one_to_one:
                self.carry[target] = ids[0]  # it leaves again, as the same item (D13)
            else:
                for i in ids:
                    self.gone[i] = True  # drains and other converters destroy what they receive

    def _lose(self, gate: str, rtype: str, amount: int, ids: list[str] | None) -> None:
        if amount > 0:
            key = (gate, rtype)
            lost, lost_ids = self.losses.get(key, (0, None if ids is None else []))
            if ids is not None and lost_ids is not None:
                lost_ids.extend(ids)
                for i in ids:
                    self.gone[i] = True
            self.losses[key] = (lost + amount, lost_ids)

    def _route_one(
        self, conn_index: int, outs: Sequence[Any], gate: str, rtype: str, item: str | None
    ) -> None:
        c = outs[conn_index]
        ids = None if item is None else [item]
        room = self.room(c.to)
        if room is not None and room < 1:
            # A unit routed to a target without room is destroyed (D6).
            self._lose(gate, rtype, 1, ids)
            return
        values = self.set_values.get(c.id)
        if item is not None and values:
            self._working(item).attrs.update(values)
        self._record_flow(c.id, gate, c.to, rtype, 1, ids, values)
        self._deliver(c.to, rtype, 1, ids)

    def _distribute(self, gate: str, rtype: str, amount: int, ids: list[str] | None) -> None:
        """Pass units through a gate within the same step (semantics 6.5, Q10). Items go one at a
        time, in the order they entered (16.9)."""
        node = self.cd.nodes[gate]
        assert isinstance(node, GateNode)
        outs = self.cd.outgoing.get(gate, ())
        weights = [self.rates[c.id] for c in outs]
        assert all(isinstance(w, int) for w in weights), (
            "'all' out of a gate is rejected at compile"
        )
        ws = [w for w in weights if isinstance(w, int)]
        total = sum(ws)
        if node.distribution == "deterministic":
            # SEMANTICS-OPEN: Q10
            if total == 0:
                self._lose(gate, rtype, amount, ids)
                return
            cycle = [i for i, w in enumerate(ws) for _ in range(w)]
            for n in range(amount):
                pos = self.gate_pos.get(gate, 0) % total
                self.gate_pos[gate] = (pos + 1) % total
                self._route_one(cycle[pos], outs, gate, rtype, None if ids is None else ids[n])
            return
        if total > 100:
            # SEMANTICS-OPEN: Q10
            if not self.gate_overfull.get(gate, False):
                self.gate_overfull[gate] = True
                self.violations.append((gate, f"percentages sum to {total}, more than 100"))
            self._lose(gate, rtype, amount, ids)
            return
        for n in range(amount):
            item = None if ids is None else ids[n]
            index = self.gate_draws.get(gate, 0)
            self.gate_draws[gate] = index + 1
            u = uniform(self.seed, self.t, f"gate:{gate}", index, 0, 99)
            cumulative = 0
            chosen = -1
            for i, w in enumerate(ws):
                cumulative += w
                if u < cumulative:
                    chosen = i
                    break
            if chosen < 0:
                self._lose(gate, rtype, 1, None if item is None else [item])
            else:
                self._route_one(chosen, outs, gate, rtype, item)

    def _fire(self, nid: str) -> None:
        node = self.cd.nodes[nid]
        kind = node.kind
        if kind == "converter":
            self._fire_converter(nid)
        elif kind == "trader":
            self._fire_trader(nid)
        else:
            group = resolution_group(node)
            mode, how = group.split("-")
            if kind == "gate" and mode == "push":
                # SEMANTICS-OPEN: Q10. An active push gate holds nothing and operates on nothing.
                self.fired[nid] = False
                return
            conns = (
                self.cd.incoming.get(nid, ()) if mode == "pull" else self.cd.outgoing.get(nid, ())
            )
            self._operate(nid, conns, how)

    def _move(self, c: Any, nid: str, key: str, rate: Rate) -> _Move:
        """A planned move of the connection's full request, fixed before anything is taken (Q27)."""
        available = self.available(c.from_, c.type, nid, key)
        return _Move(key, c.from_, c.to, c.type, self.requested(rate, available))

    def _operate(self, nid: str, conns: Sequence[Any], how: str) -> None:
        # SEMANTICS-OPEN: Q1. A connection that has already moved in this step is skipped.
        cands = [c for c in conns if not self.moved.get(c.id, False)]
        if not cands:
            self.fired[nid] = False  # operated on no connection, so not satisfied (7.2)
            return
        if how == "any":
            satisfied = True
            for c in cands:
                avail = self.available(c.from_, c.type, nid, c.id)
                req = self.requested(self.rates[c.id], avail)
                amount = max(0, _least(req, avail, self.room(c.to)))
                if amount > 0:
                    self.moved[c.id] = True
                self._claim(c.id, c.from_, c.to, c.type, amount)
                if amount < req:
                    satisfied = False
            self.fired[nid] = satisfied
            return
        moves = [self._move(c, nid, c.id, self.rates[c.id]) for c in cands]
        if self._feasible(moves, nid):
            self._claim_all(moves)
            self.fired[nid] = True
        else:
            self.fired[nid] = False

    def _claim_all(self, moves: Sequence[_Move], mark: bool = True) -> None:
        for m in moves:
            if mark and m.amount > 0:
                self.moved[m.key] = True
            self._claim(m.key, m.origin, m.target, m.rtype, m.amount, m.ids)

    def _feasible(self, moves: Sequence[_Move], operator: str) -> bool:
        """Can every move happen in full? Shared origins and targets are checked on their sums
        (8.3). Items are handed out greedily, in the order of ``moves``, which is ascending
        connection id, or leg 0 then leg 1 (D12, 16.6); the items chosen are left in each move."""
        need_from: dict[tuple[str, str], int] = {}
        need_to: dict[str, int] = {}
        reserved: set[str] = set()  # membership only
        for m in moves:
            need_to[m.target] = need_to.get(m.target, 0) + m.amount
            kind = self.cd.kind(m.origin)
            if kind == "pool" and m.rtype in self.item_types:
                free = [i for i in self._free(m.key, m.origin, m.rtype) if i not in reserved]
                if len(free) < m.amount:
                    return False
                m.ids = free[: m.amount]
                reserved.update(m.ids)
            else:
                need = (m.origin, m.rtype)
                need_from[need] = need_from.get(need, 0) + m.amount
        for (origin, rtype), amount in sorted(need_from.items()):
            if origin == operator and self.cd.kind(origin) == "converter":
                continue  # a converter creates its own outputs
            avail = self.available(origin, rtype, operator, "")
            if avail is not None and amount > avail:
                return False
        for target, amount in sorted(need_to.items()):
            if target == operator and self.cd.kind(target) == "converter":
                continue  # a converter consumes its own inputs
            room = self.room(target)
            if room is not None and amount > room:
                return False
        return True

    def _fire_converter(self, nid: str) -> None:
        """One atomic conversion, or nothing (semantics 6.4, D4)."""
        ins = [c for c in self.cd.incoming.get(nid, ()) if not self.moved.get(c.id, False)]
        outs = [c for c in self.cd.outgoing.get(nid, ()) if not self.moved.get(c.id, False)]
        if not ins and not outs:
            self.fired[nid] = False
            return
        moves_in = [self._move(c, nid, c.id, self.rates[c.id]) for c in ins]
        moves_out = [
            _Move(c.id, c.from_, c.to, c.type, self.requested(self.rates[c.id], Unlimited))
            for c in outs
        ]
        if not self._feasible([*moves_in, *moves_out], nid):
            self.fired[nid] = False
            return
        self._claim_all(moves_in)
        pair = self.cd.one_to_one.get(nid)
        if pair is not None:
            # The item taken leaves again with its id, as the outgoing connection's type (D13).
            for m in moves_out:
                if m.key == pair[1] and nid in self.carry:
                    self._retype(self.carry[nid], m.rtype)
                    m.ids = [self.carry[nid]]
        self._claim_all(moves_out)
        self.fired[nid] = True

    def _fire_trader(self, nid: str) -> None:
        """Both legs in full, or neither (semantics 6.7, Q12)."""
        node = self.cd.nodes[nid]
        legs: tuple[Leg, Leg] = node.legs  # type: ignore[union-attr]
        rates = self.leg_rates[nid]
        # SEMANTICS-OPEN: Q12. Legs are named "<trader id>[0]" and "<trader id>[1]".
        moves = [self._move(leg, nid, f"{nid}[{i}]", rates[i]) for i, leg in enumerate(legs)]
        if not self._feasible(moves, nid):
            self.fired[nid] = False
            return
        self._claim_all(moves, mark=False)
        self.fired[nid] = True

    # --- phases 5 and 6: commit and post ---------------------------------------------------------

    def _commit_and_post(self) -> tuple[State, list[Event]]:
        cd, t = self.cd, self.t
        raw: dict[str, dict[str, int]] = {p: dict(v) for p, v in self.amounts0.items()}
        for (pool, rtype), amount in self.out_claims.items():
            raw[pool][rtype] = raw[pool].get(rtype, 0) - amount
        for pool, arrived in self.arrivals.items():
            for rtype, amount in arrived.items():
                raw[pool][rtype] = raw[pool].get(rtype, 0) + amount
        amounts = _normalise(raw, cd.pools)
        held, items = self._commit_items()

        delays = self._commit_delays()
        gate_counters = {
            g: p
            for g, p in sorted(self.gate_pos.items())
            if p != 0 and isinstance(cd.nodes[g], GateNode)
        }

        trigger_events: list[Event] = []
        triggered: list[str] = []
        for c in cd.triggers:
            if self.fired.get(c.from_, False):
                trigger_events.append(
                    {"kind": "trigger", "step": t, "conn": c.id, "from": c.from_, "to": c.to}
                )
                if c.to not in triggered:
                    triggered.append(c.to)

        registers, faults = _compute_registers(cd, amounts, self.registers0, t, self.seed)
        self.violations.extend(faults)
        for a in cd.assertions:
            env = ex.Env(amounts, registers, cd.params, t, self.seed)
            ok = ex.evaluate(cd.conditions[a], env)
            self.violations.extend((a, m) for m in env.faults)
            if ok == 0:
                node = cd.nodes[a]
                self.violations.append((a, node.message))  # type: ignore[union-attr]
        end_events: list[Event] = []
        for e in cd.ends:
            env = ex.Env(amounts, registers, cd.params, t, self.seed)
            holds = ex.evaluate(cd.conditions[e], env)
            self.violations.extend((e, m) for m in env.faults)
            if holds != 0:
                end_events.append({"kind": "end", "step": t, "source": e})

        events: list[Event] = []
        for conn, f in self.flows.items():
            flow: Event = {
                "kind": "flow",
                "step": t,
                "conn": conn,
                "from": f.origin,
                "to": f.target,
                "type": f.rtype,
                "amount": f.amount,
            }
            if f.ids is not None:
                flow["items"] = f.ids
            if f.set is not None:
                flow["set"] = f.set
            events.append(flow)
        for (gate, rtype), (amount, lost_ids) in self.losses.items():
            loss: Event = {"kind": "loss", "step": t, "node": gate, "type": rtype, "amount": amount}
            if lost_ids is not None:
                loss["items"] = lost_ids
            events.append(loss)
        events.extend(trigger_events)
        events.extend(_violation(t, s, m) for s, m in sorted(self.violations, key=lambda v: v[0]))
        events.append(_state_event(cd, t, amounts, registers, held, delays))
        events.extend(end_events)

        new_state = State.model_construct(
            step=t + 1,
            seed=self.seed,
            amounts=amounts,
            registers=registers,
            triggered=tuple(sorted(triggered)),
            delays=delays,
            gate_counters=gate_counters,
            ended=bool(end_events),
            items=items,
            held=held,
        )
        return new_state, events

    def _commit_items(
        self,
    ) -> tuple[dict[str, dict[str, tuple[str, ...]]], dict[str, ItemRecord]]:
        """Pool lists and item records after the step (semantics 16.3): items that left are
        removed, arrivals are appended in the order they were claimed (D9), and attributes and
        types take the values worked out along each item's path."""
        if not self.item_types:
            return self.st.held, self.st.items
        held: dict[str, dict[str, tuple[str, ...]]] = {}
        for p in self.cd.pools:
            before = self.held0.get(p, {})
            new = self.arrived.get(p, {})
            if not new and not self.left.get(p, False):
                if before:
                    held[p] = before
                continue
            row: dict[str, tuple[str, ...]] = {}
            for rtype in sorted({*before, *new}):
                ids = [i for i in before.get(rtype, ()) if i not in self.taken]
                ids.extend(new.get(rtype, ()))
                if ids:
                    row[rtype] = tuple(ids)
            if row:
                held[p] = row
        items = dict(self.items0)
        for i, w in self.work.items():
            items[i] = ItemRecord.model_construct(type=w.type, attrs=w.attrs)
        for i in self.gone:
            items.pop(i, None)
        return held, items

    def _commit_delays(self) -> dict[str, tuple[DelayEntry, ...]]:
        """Release due units in arrival order, then enqueue arrivals (semantics 6.6, Q9). An entry
        of an item type carries its ids, which leave and arrive in the same order (16.9)."""
        out: dict[str, tuple[DelayEntry, ...]] = {}
        names = sorted({*self.st.delays, *self.delay_in})
        for d in names:
            queue: list[list[Any]] = [
                [e[0], e[1], list(e[2]) if len(e) == 3 else None] for e in self.st.delays.get(d, ())
            ]
            released = self.delay_out.get(d, 0)
            for entry in queue:
                if released == 0:
                    break
                if entry[0] <= self.t:
                    taken = min(entry[1], released)
                    entry[1] -= taken
                    if entry[2] is not None:
                        del entry[2][:taken]
                    released -= taken
            queue = [e for e in queue if e[1] > 0]
            arrived = self.delay_in.get(d, 0)
            if arrived > 0:
                wait = self.eval0(self.cd.delay_times[d], d)
                if wait < 1:
                    # SEMANTICS-OPEN: Q9
                    self.violations.append((d, f"delay time {wait} is below 1; 1 is used"))
                    wait = 1
                due = self.t + wait
                ids = self.delay_ids_in.get(d)
                if queue and queue[-1][0] == due:
                    queue[-1][1] += arrived
                    if ids is not None and queue[-1][2] is not None:
                        queue[-1][2].extend(ids)
                else:
                    queue.append([due, arrived, None if ids is None else list(ids)])
            if queue:
                out[d] = tuple(
                    (e[0], e[1]) if e[2] is None else (e[0], e[1], tuple(e[2])) for e in queue
                )
        return out
