"""A diagram in the cadCAD state-update-block convention, shared by the radCAD and cadCAD adapters.

docs/PLAN.md, "Swappable backends": radCAD and cadCAD share function signatures, so one compiler
serves both. A policy takes ``(params, substep, state_history, previous_state)`` and a state update
also takes ``policy_input``. This module imports neither library; the adapters in ``adapters/`` do.

How a diagram maps onto the convention:

- One state-update block. Its single policy calls `step()` once per timestep and passes the new state
  and the step's events as its signal; one state update per variable copies its value out of that
  signal. So `step()` runs once per timestep however many variables there are.
- State variables: one per pool (its total) and one per register, for analysis in the usual cadCAD
  data frame, plus three private ones: ``_mekhane`` (the engine state, minus the seed), ``_events``
  (the events of the step just applied) and ``_halted``.
- Each run of a sweep is its own simulation with its own initial state, because registers can depend on
  swept parameters. The system parameter ``mekhane_run`` tells the policy which run it is in. Run ``i``
  of a parameter combination uses seed ``seed + i`` (Q16), and every combination uses the same seeds.
- Once a run ends, or halts on a violation, later timesteps change nothing and carry no events, so the
  rebuilt trace stops where the native runner's stops.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from mekhane.runners.protocol import (
    DiagramLike,
    InputAction,
    InputsByStep,
    RunResult,
    param_grid,
)
from mekhane.schema.state import State
from mekhane.semantics.compile import CompiledDiagram, compile_diagram
from mekhane.semantics.step import Event, initial_state, step
from mekhane.trace.trace import Trace, make_header

STATE_VAR = "_mekhane"
EVENTS_VAR = "_events"
HALTED_VAR = "_halted"
RUN_PARAM = "mekhane_run"


@dataclass(frozen=True)
class BlockRun:
    """One run: its seed, its diagram parameters and its cadCAD initial state."""

    index: int
    seed: int
    params: dict[str, int]
    initial_state: dict[str, Any]
    initial_events: list[Event]

    @property
    def system_params(self) -> dict[str, Any]:
        return {RUN_PARAM: self.index}


@dataclass(frozen=True)
class BlockModel:
    """Everything an adapter needs to hand a diagram to radCAD or cadCAD."""

    diagram: CompiledDiagram
    runs: tuple[BlockRun, ...]
    state_update_blocks: list[dict[str, dict[str, Any]]]
    variables: tuple[str, ...]


def _engine_state(state: State) -> dict[str, Any]:
    data = state.to_json()
    data.pop("seed")
    return data


def _variables(state: State) -> dict[str, int]:
    out: dict[str, int] = {p: sum(held.values()) for p, held in state.amounts.items()}
    out.update(state.registers)
    return out


class StepPolicy:
    """The single policy: apply one step of the run this simulation belongs to."""

    def __init__(
        self,
        compiled: Sequence[CompiledDiagram],
        run_compiled: Sequence[int],
        seeds: Sequence[int],
        inputs: Mapping[int, Sequence[InputAction]],
        halt_on_violation: bool,
    ) -> None:
        self.compiled = list(compiled)
        self.run_compiled = list(run_compiled)
        self.seeds = list(seeds)
        self.inputs = {int(k): list(v) for k, v in inputs.items()}
        self.halt_on_violation = halt_on_violation

    def __call__(
        self,
        params: Mapping[str, Any],
        substep: int,
        state_history: Any,
        previous_state: Mapping[str, Any],
        additional_objs: Any = None,
    ) -> dict[str, Any]:
        """``additional_objs`` is cadCAD's optional fifth argument; radCAD passes four."""
        run = int(params[RUN_PARAM])
        raw = previous_state[STATE_VAR]
        if raw["ended"] or previous_state[HALTED_VAR]:
            return {STATE_VAR: raw, EVENTS_VAR: [], HALTED_VAR: previous_state[HALTED_VAR]}
        state = State.model_validate({**raw, "seed": self.seeds[run]})
        cd = self.compiled[self.run_compiled[run]]
        new_state, events = step(cd, state, self.inputs.get(state.step, ()))
        halted = self.halt_on_violation and any(e["kind"] == "violation" for e in events)
        return {STATE_VAR: _engine_state(new_state), EVENTS_VAR: events, HALTED_VAR: halted}


StateUpdate = Callable[..., tuple[str, Any]]


def copy_from_signal(name: str) -> StateUpdate:
    """A state update that copies one private variable out of the policy's signal.

    State updates are plain functions with exactly five positional parameters, because cadCAD counts
    them through ``__code__.co_argcount``.
    """

    def update(
        params: Mapping[str, Any],
        substep: int,
        state_history: Any,
        previous_state: Mapping[str, Any],
        policy_input: Mapping[str, Any],
    ) -> tuple[str, Any]:
        return name, policy_input[name]

    return update


def variable_from_state(name: str, is_pool: bool) -> StateUpdate:
    """A state update for a pool total or a register value, read from the new engine state."""

    def update(
        params: Mapping[str, Any],
        substep: int,
        state_history: Any,
        previous_state: Mapping[str, Any],
        policy_input: Mapping[str, Any],
    ) -> tuple[str, Any]:
        raw = policy_input[STATE_VAR]
        if is_pool:
            return name, sum(raw["amounts"][name].values())
        return name, int(raw["registers"][name])

    return update


def compile_blocks(
    diagram: DiagramLike,
    *,
    runs: int = 1,
    seed: int = 0,
    params: Mapping[str, int] | None = None,
    grid: Mapping[str, Sequence[int]] | None = None,
    inputs: InputsByStep | None = None,
    halt_on_violation: bool = False,
    items: str | None = None,
) -> BlockModel:
    """Compile a diagram for radCAD or cadCAD.

    ``params`` overrides diagram parameters for every run. ``grid`` sweeps parameters: every
    combination of its values (in the order the keys are given, the last varying fastest) is run
    ``runs`` times, with seeds ``seed`` to ``seed + runs - 1``. ``items`` overrides the diagram's
    `items` field: "tracked" or "counted" (semantics 16.12).
    """
    if runs < 1:
        raise ValueError("runs must be at least 1")
    base = compile_diagram(diagram, params, items)
    combos = param_grid(grid)
    compiled: list[CompiledDiagram] = []
    block_runs: list[BlockRun] = []
    run_compiled: list[int] = []
    seeds: list[int] = []
    for combo in combos:
        cd = compile_diagram(base, {**base.params, **combo}) if combo else base
        compiled.append(cd)
        for i in range(runs):
            run_seed = seed + i
            state, events = initial_state(cd, run_seed)
            block_runs.append(
                BlockRun(
                    index=len(block_runs),
                    seed=run_seed,
                    params=dict(cd.params),
                    initial_state={
                        **_variables(state),
                        STATE_VAR: _engine_state(state),
                        EVENTS_VAR: [],
                        HALTED_VAR: False,
                    },
                    initial_events=events,
                )
            )
            run_compiled.append(len(compiled) - 1)
            seeds.append(run_seed)
    variables = tuple([*base.pools, *base.computed_registers, *base.interactive_registers])
    updates: dict[str, Any] = {
        name: copy_from_signal(name) for name in (STATE_VAR, EVENTS_VAR, HALTED_VAR)
    }
    for p in base.pools:
        updates[p] = variable_from_state(p, is_pool=True)
    for r in sorted([*base.computed_registers, *base.interactive_registers]):
        updates[r] = variable_from_state(r, is_pool=False)
    policy = StepPolicy(compiled, run_compiled, seeds, inputs or {}, halt_on_violation)
    blocks = [{"policies": {"mekhane_step": policy}, "variables": updates}]
    return BlockModel(base, tuple(block_runs), blocks, variables)


def rebuild_result(
    model: BlockModel,
    rows: Iterable[Mapping[str, Any]],
    *,
    backend: str,
    run_key: str = "simulation",
) -> RunResult:
    """Turn a backend's result rows back into mekhane traces, one per run.

    ``run_key`` names the row column that identifies the run: each run is its own simulation.
    Rows for a timestep after the run ended carry no events and are left out of the trace.
    """
    by_run: dict[int, list[Mapping[str, Any]]] = {}
    for row in rows:
        by_run.setdefault(int(row[run_key]), []).append(row)
    traces: list[Trace] = []
    for run in model.runs:
        trace = Trace(
            make_header(
                model.diagram.diagram,
                seed=run.seed,
                params=run.params,
                backend=backend,
                items=model.diagram.items_mode,
            )
        )
        trace.events.extend(run.initial_events)
        final = {**run.initial_state[STATE_VAR], "seed": run.seed}
        last_by_timestep: dict[int, Mapping[str, Any]] = {}
        for row in by_run.get(run.index, []):
            last_by_timestep[int(row["timestep"])] = row  # rows arrive in substep order
        for t in sorted(last_by_timestep):
            row = last_by_timestep[t]
            if t == 0 or not row[EVENTS_VAR]:
                continue
            trace.events.extend(row[EVENTS_VAR])
            trace.steps_run += 1
            final = {**row[STATE_VAR], "seed": run.seed}
        trace.final_state = State.model_validate(final)
        traces.append(trace)
    return RunResult(traces)
