"""One simulation step (semantics section 8) and the initial state (sections 6.8 and 11).

`step()` is pure: no I/O, no globals, no clock, no `random`. Every random draw comes from
`mekhane.semantics.draw`. Working data lives in a `_Step` object created for one call and dropped
after it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import TypeAdapter, ValidationError

from mekhane.schema.diagram import Diagram, GateNode, Leg, Node, PoolNode, RegisterNode
from mekhane.schema.state import ClickInput, Input, SetInput, State
from mekhane.semantics import expr as ex
from mekhane.semantics.compile import CompiledDiagram, compile_diagram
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
) -> tuple[State, list[Event]]:
    """The state before step 0, and the events of step -1: violations raised while computing the
    initial registers (Q15), then the initial ``state`` event."""
    cd = compile_diagram(diagram, params)
    raw: dict[str, dict[str, int]] = {}
    for p in cd.pools:
        node = cd.nodes[p]
        assert isinstance(node, PoolNode)
        raw[p] = dict(node.initial)
    amounts = _normalise(raw, cd.pools)
    interactive: dict[str, int] = {}
    for r in cd.interactive_registers:
        node = cd.nodes[r]
        assert isinstance(node, RegisterNode) and node.initial is not None
        interactive[r] = node.initial
    registers, faults = _compute_registers(cd, amounts, interactive, 0, seed)
    # SEMANTICS-OPEN: Q15
    events = [_violation(-1, s, m) for s, m in sorted(faults, key=lambda f: f[0])]
    events.append({"kind": "state", "step": -1, "amounts": amounts, "registers": registers})
    state = State(
        step=0,
        seed=seed,
        amounts=amounts,
        registers=registers,
        triggered=(),
        delays={},
        gate_counters={},
        ended=False,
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
            d: sum(a for due, a in q if due <= self.t) for d, q in sorted(st.delays.items())
        }
        self.out_claims: dict[tuple[str, str], int] = {}
        self.in_claims: dict[str, int] = {}
        self.arrivals: dict[str, dict[str, int]] = {}
        self.delay_in: dict[str, int] = {}
        self.delay_out: dict[str, int] = {}
        self.moved: dict[str, bool] = {}
        self.flows: dict[str, list[Any]] = {}
        self.losses: dict[tuple[str, str], int] = {}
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

    def available(self, origin: str, rtype: str, operator: str) -> int | None:
        kind = self.cd.kind(origin)
        if kind == "source":
            return Unlimited
        if kind == "pool":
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

    def _record_flow(self, conn: str, origin: str, target: str, rtype: str, amount: int) -> None:
        # SEMANTICS-OPEN: Q2. One flow event per connection per step, at its first movement.
        f = self.flows.get(conn)
        if f is None:
            self.flows[conn] = [origin, target, rtype, amount]
        else:
            f[3] += amount

    def _claim(self, conn: str, origin: str, target: str, rtype: str, amount: int) -> None:
        """Move ``amount`` along a connection: reserve it at the origin and deliver it."""
        if amount <= 0:
            return
        self._record_flow(conn, origin, target, rtype, amount)
        kind = self.cd.kind(origin)
        if kind == "pool":
            key = (origin, rtype)
            self.out_claims[key] = self.out_claims.get(key, 0) + amount
        elif kind == "delay":
            self.delay_out[origin] = self.delay_out.get(origin, 0) + amount
        self._deliver(target, rtype, amount)

    def _deliver(self, target: str, rtype: str, amount: int) -> None:
        kind = self.cd.kind(target)
        if kind == "pool":
            self.in_claims[target] = self.in_claims.get(target, 0) + amount
            arrived = self.arrivals.setdefault(target, {})
            arrived[rtype] = arrived.get(rtype, 0) + amount
        elif kind == "delay":
            self.delay_in[target] = self.delay_in.get(target, 0) + amount
        elif kind == "gate":
            self._distribute(target, rtype, amount)
        # drains and converters destroy what they receive

    def _lose(self, gate: str, rtype: str, amount: int) -> None:
        if amount > 0:
            key = (gate, rtype)
            self.losses[key] = self.losses.get(key, 0) + amount

    def _route_one(self, conn_index: int, outs: Sequence[Any], gate: str, rtype: str) -> None:
        c = outs[conn_index]
        room = self.room(c.to)
        if room is not None and room < 1:
            # A unit routed to a target without room is destroyed (D6).
            self._lose(gate, rtype, 1)
            return
        self._record_flow(c.id, gate, c.to, rtype, 1)
        self._deliver(c.to, rtype, 1)

    def _distribute(self, gate: str, rtype: str, amount: int) -> None:
        """Pass units through a gate within the same step (semantics 6.5, Q10)."""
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
                self._lose(gate, rtype, amount)
                return
            cycle = [i for i, w in enumerate(ws) for _ in range(w)]
            for _ in range(amount):
                pos = self.gate_pos.get(gate, 0) % total
                self.gate_pos[gate] = (pos + 1) % total
                self._route_one(cycle[pos], outs, gate, rtype)
            return
        if total > 100:
            # SEMANTICS-OPEN: Q10
            if not self.gate_overfull.get(gate, False):
                self.gate_overfull[gate] = True
                self.violations.append((gate, f"percentages sum to {total}, more than 100"))
            self._lose(gate, rtype, amount)
            return
        for _ in range(amount):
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
                self._lose(gate, rtype, 1)
            else:
                self._route_one(chosen, outs, gate, rtype)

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

    def _operate(self, nid: str, conns: Sequence[Any], how: str) -> None:
        # SEMANTICS-OPEN: Q1. A connection that has already moved in this step is skipped.
        cands = [c for c in conns if not self.moved.get(c.id, False)]
        if not cands:
            self.fired[nid] = False  # operated on no connection, so not satisfied (7.2)
            return
        if how == "any":
            satisfied = True
            for c in cands:
                avail = self.available(c.from_, c.type, nid)
                req = self.requested(self.rates[c.id], avail)
                amount = max(0, _least(req, avail, self.room(c.to)))
                if amount > 0:
                    self.moved[c.id] = True
                self._claim(c.id, c.from_, c.to, c.type, amount)
                if amount < req:
                    satisfied = False
            self.fired[nid] = satisfied
            return
        plan = [
            (c, self.requested(self.rates[c.id], self.available(c.from_, c.type, nid)))
            for c in cands
        ]
        if self._feasible([(c.from_, c.to, c.type, r) for c, r in plan], nid):
            for c, req in plan:
                if req > 0:
                    self.moved[c.id] = True
                self._claim(c.id, c.from_, c.to, c.type, req)
            self.fired[nid] = True
        else:
            self.fired[nid] = False

    def _feasible(self, moves: Sequence[tuple[str, str, str, int]], operator: str) -> bool:
        """Can every move happen in full, with shared origins and targets checked on their sums?"""
        need_from: dict[tuple[str, str], int] = {}
        need_to: dict[str, int] = {}
        for origin, target, rtype, amount in moves:
            need_from[(origin, rtype)] = need_from.get((origin, rtype), 0) + amount
            need_to[target] = need_to.get(target, 0) + amount
        for (origin, rtype), amount in sorted(need_from.items()):
            if origin == operator and self.cd.kind(origin) == "converter":
                continue  # a converter creates its own outputs
            avail = self.available(origin, rtype, operator)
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
        plan_in = [
            (c, self.requested(self.rates[c.id], self.available(c.from_, c.type, nid))) for c in ins
        ]
        plan_out = [(c, self.requested(self.rates[c.id], Unlimited)) for c in outs]
        moves = [(c.from_, c.to, c.type, r) for c, r in plan_in + plan_out]
        if not self._feasible(moves, nid):
            self.fired[nid] = False
            return
        for c, req in plan_in + plan_out:
            if req > 0:
                self.moved[c.id] = True
            self._claim(c.id, c.from_, c.to, c.type, req)
        self.fired[nid] = True

    def _fire_trader(self, nid: str) -> None:
        """Both legs in full, or neither (semantics 6.7, Q12)."""
        node = self.cd.nodes[nid]
        legs: tuple[Leg, Leg] = node.legs  # type: ignore[union-attr]
        rates = self.leg_rates[nid]
        plan = [
            (leg, self.requested(rates[i], self.available(leg.from_, leg.type, nid)))
            for i, leg in enumerate(legs)
        ]
        if not self._feasible([(leg.from_, leg.to, leg.type, r) for leg, r in plan], nid):
            self.fired[nid] = False
            return
        for i, (leg, req) in enumerate(plan):
            # SEMANTICS-OPEN: Q12. Legs are named "<trader id>[0]" and "<trader id>[1]".
            self._claim(f"{nid}[{i}]", leg.from_, leg.to, leg.type, req)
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
        for conn, (origin, target, rtype, amount) in self.flows.items():
            events.append(
                {
                    "kind": "flow",
                    "step": t,
                    "conn": conn,
                    "from": origin,
                    "to": target,
                    "type": rtype,
                    "amount": amount,
                }
            )
        for (gate, rtype), amount in self.losses.items():
            events.append(
                {"kind": "loss", "step": t, "node": gate, "type": rtype, "amount": amount}
            )
        events.extend(trigger_events)
        events.extend(_violation(t, s, m) for s, m in sorted(self.violations, key=lambda v: v[0]))
        events.append({"kind": "state", "step": t, "amounts": amounts, "registers": registers})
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
        )
        return new_state, events

    def _commit_delays(self) -> dict[str, tuple[tuple[int, int], ...]]:
        """Release due units in arrival order, then enqueue arrivals (semantics 6.6, Q9)."""
        out: dict[str, tuple[tuple[int, int], ...]] = {}
        names = sorted({*self.st.delays, *self.delay_in})
        for d in names:
            queue = [list(entry) for entry in self.st.delays.get(d, ())]
            released = self.delay_out.get(d, 0)
            for entry in queue:
                if released == 0:
                    break
                if entry[0] <= self.t:
                    taken = min(entry[1], released)
                    entry[1] -= taken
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
                if queue and queue[-1][0] == due:
                    queue[-1][1] += arrived
                else:
                    queue.append([due, arrived])
            if queue:
                out[d] = tuple((e[0], e[1]) for e in queue)
        return out
