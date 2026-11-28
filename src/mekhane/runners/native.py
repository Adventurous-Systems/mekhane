"""The native runner: a plain loop over `step()` (semantics section 11)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence

from mekhane.runners.protocol import (
    DiagramLike,
    InputsByStep,
    RunResult,
    StepResult,
    param_grid,
)
from mekhane.semantics.compile import compile_diagram
from mekhane.semantics.step import initial_state, step
from mekhane.trace.trace import Trace, make_header


class NativeRunner:
    name = "native"

    def stepper(
        self,
        diagram: DiagramLike,
        *,
        params: Mapping[str, int] | None = None,
        seed: int = 0,
        inputs: InputsByStep | None = None,
        halt_on_violation: bool = False,
        items: str | None = None,
    ) -> Iterator[StepResult]:
        """Yield the initial state as step -1, then one result per step until the run ends.

        ``items`` overrides the diagram's `items` field: "tracked" or "counted" (semantics 16.12).
        """
        cd = compile_diagram(diagram, params, items)
        state, events = initial_state(cd, seed)
        yield StepResult(-1, state, events)
        while not state.ended:
            t = state.step
            state, events = step(cd, state, list((inputs or {}).get(t, ())))
            yield StepResult(t, state, events)
            if halt_on_violation and any(e["kind"] == "violation" for e in events):
                return

    def run(
        self,
        diagram: DiagramLike,
        *,
        steps: int,
        runs: int = 1,
        params: Mapping[str, int] | None = None,
        seed: int = 0,
        inputs: InputsByStep | None = None,
        halt_on_violation: bool = False,
        items: str | None = None,
    ) -> RunResult:
        if steps < 0 or runs < 1:
            raise ValueError("steps must be at least 0 and runs at least 1")
        cd = compile_diagram(diagram, params, items)
        traces = []
        for i in range(runs):
            # SEMANTICS-OPEN: Q16
            run_seed = seed + i
            trace = Trace(
                make_header(
                    cd.diagram,
                    seed=run_seed,
                    params=cd.params,
                    backend=self.name,
                    items=cd.items_mode,
                )
            )
            for result in self.stepper(
                cd, seed=run_seed, inputs=inputs, halt_on_violation=halt_on_violation
            ):
                trace.events.extend(result.events)
                trace.final_state = result.state
                if result.step >= 0:
                    trace.steps_run += 1
                if trace.steps_run >= steps:
                    break
            traces.append(trace)
        return RunResult(traces)

    def sweep(
        self,
        diagram: DiagramLike,
        *,
        steps: int,
        grid: Mapping[str, Sequence[int]] | None = None,
        runs: int = 1,
        params: Mapping[str, int] | None = None,
        seed: int = 0,
        inputs: InputsByStep | None = None,
        halt_on_violation: bool = False,
        items: str | None = None,
    ) -> RunResult:
        """Every combination of ``grid``'s values, each run ``runs`` times with seeds ``seed`` up,
        in the same order as the radCAD and cadCAD runners' sweeps."""
        base = compile_diagram(diagram, params, items)
        traces = []
        for combo in param_grid(grid):
            cd = compile_diagram(base, {**base.params, **combo}) if combo else base
            result = self.run(
                cd,
                steps=steps,
                runs=runs,
                seed=seed,
                inputs=inputs,
                halt_on_violation=halt_on_violation,
            )
            traces.extend(result.traces)
        return RunResult(traces)
