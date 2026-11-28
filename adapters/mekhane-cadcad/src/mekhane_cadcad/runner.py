"""The cadCAD runner: compiles a diagram with `mekhane.runners.blocks` and runs it on cadCAD."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from cadCAD.configuration import Experiment
from cadCAD.configuration.utils import config_sim
from cadCAD.engine import ExecutionContext, ExecutionMode, Executor

from mekhane.runners.blocks import BlockModel, compile_blocks, rebuild_result
from mekhane.runners.native import NativeRunner
from mekhane.runners.protocol import DiagramLike, InputsByStep, RunResult, StepResult


class CadcadRunner:
    """Runs on cadCAD. ``mode`` is ``single`` (the default) or ``multi``. cadCAD's multi mode starts
    one process per run, so keep it for small sweeps."""

    name = "cadcad"

    def __init__(self, *, mode: str = "single", deepcopy: bool = True) -> None:
        if mode not in ("single", "multi"):
            raise ValueError("mode is 'single' or 'multi'")
        self.mode = mode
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
        """cadCAD's own records: one simulation per run, cadCAD columns plus the variables."""
        if steps < 0:
            raise ValueError("steps must be at least 0")
        experiment = Experiment()
        for run in model.runs:
            experiment.append_model(
                sim_configs=config_sim({"N": 1, "T": range(steps), "M": run.system_params}),
                initial_state=run.initial_state,
                partial_state_update_blocks=model.state_update_blocks,
            )
        multi = self.mode == "multi" and len(model.runs) > 1
        mode = ExecutionMode().multi_mode if multi else ExecutionMode().single_mode
        context = ExecutionContext(mode, additional_objs={"deepcopy_off": not self.deepcopy})
        executor = Executor(exec_context=context, configs=experiment.configs, supress_print=True)
        records, _, _ = executor.execute()
        rows: list[dict[str, Any]] = list(records)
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
        """cadCAD has no step-at-a-time interface, so the live view uses the native loop, which
        the equivalence tests hold to the same results."""
        return NativeRunner().stepper(
            diagram,
            params=params,
            seed=seed,
            inputs=inputs,
            halt_on_violation=halt_on_violation,
            items=items,
        )
