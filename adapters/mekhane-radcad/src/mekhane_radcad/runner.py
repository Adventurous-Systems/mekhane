"""The radCAD runner: compiles a diagram with `mekhane.runners.blocks` and runs it on radCAD."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from radcad import Backend, Engine, Experiment, Model, Simulation

from mekhane.runners.blocks import EVENTS_VAR, STATE_VAR, BlockModel, compile_blocks, rebuild_result
from mekhane.runners.protocol import DiagramLike, InputsByStep, RunResult, StepResult
from mekhane.schema.state import State


class RadcadRunner:
    """Runs on radCAD. ``backend`` is a radCAD backend name: ``SINGLE_PROCESS`` (the default, and
    the easiest to debug), ``PATHOS`` or ``MULTIPROCESSING`` for parallel sweeps, or ``RAY``."""

    name = "radcad"

    def __init__(
        self,
        *,
        backend: str = "SINGLE_PROCESS",
        processes: int | None = None,
        deepcopy: bool = True,
    ) -> None:
        self.backend = Backend[backend]
        self.processes = processes
        self.deepcopy = deepcopy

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
        return self.sweep(
            diagram,
            steps=steps,
            runs=runs,
            params=params,
            seed=seed,
            inputs=inputs,
            halt_on_violation=halt_on_violation,
            items=items,
        )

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
        """Every combination of ``grid``'s values, each run ``runs`` times with seeds ``seed`` up."""
        model = compile_blocks(
            diagram,
            runs=runs,
            seed=seed,
            params=params,
            grid=grid,
            inputs=inputs,
            halt_on_violation=halt_on_violation,
            items=items,
        )
        return rebuild_result(model, self.raw(model, steps), backend=self.name)

    def raw(self, model: BlockModel, steps: int) -> list[dict[str, Any]]:
        """radCAD's own result rows: one simulation per run, cadCAD columns plus the variables."""
        if steps < 0:
            raise ValueError("steps must be at least 0")
        simulations = [
            Simulation(
                model=Model(
                    initial_state=run.initial_state,
                    state_update_blocks=model.state_update_blocks,
                    params=run.system_params,
                ),
                timesteps=steps,
                runs=1,
            )
            for run in model.runs
        ]
        experiment = Experiment(simulations)
        options: dict[str, Any] = {"backend": self.backend, "deepcopy": self.deepcopy}
        if self.processes is not None:
            options["processes"] = self.processes
        experiment.engine = Engine(**options)
        rows: list[dict[str, Any]] = experiment.run()
        return rows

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
        """One step at a time through radCAD's iterable model, starting with the initial state."""
        model = compile_blocks(
            diagram,
            seed=seed,
            params=params,
            inputs=inputs,
            halt_on_violation=halt_on_violation,
            items=items,
        )
        run = model.runs[0]
        yield StepResult(
            -1,
            State.model_validate({**run.initial_state[STATE_VAR], "seed": seed}),
            run.initial_events,
        )
        iterable = Model(
            initial_state=run.initial_state,
            state_update_blocks=model.state_update_blocks,
            params=run.system_params,
        )
        for current in iterable:
            row = current.state
            if not row[EVENTS_VAR]:
                return
            state = State.model_validate({**row[STATE_VAR], "seed": seed})
            yield StepResult(state.step - 1, state, list(row[EVENTS_VAR]))
