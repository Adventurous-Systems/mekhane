"""The runner protocol: the one interface every backend implements (docs/PLAN.md, "Swappable backends")."""

from __future__ import annotations

import itertools
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from mekhane.schema.diagram import Diagram
from mekhane.schema.state import ClickInput, SetInput, State
from mekhane.semantics.compile import CompiledDiagram
from mekhane.trace.trace import Event, Trace

DiagramLike = Mapping[str, Any] | Diagram | CompiledDiagram
InputAction = ClickInput | SetInput | Mapping[str, Any]
InputsByStep = Mapping[int, Sequence[InputAction]]


@dataclass(frozen=True)
class StepResult:
    """One step: its number, the state after it, and its events. Step -1 is the initial state."""

    step: int
    state: State
    events: list[Event]


@dataclass
class RunResult:
    """One trace per run. Run ``i`` used seed ``seed + i`` (Q16)."""

    traces: list[Trace]

    @property
    def trace(self) -> Trace:
        return self.traces[0]


class Runner(Protocol):
    name: str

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
    ) -> RunResult: ...

    def stepper(
        self,
        diagram: DiagramLike,
        *,
        params: Mapping[str, int] | None = None,
        seed: int = 0,
        inputs: InputsByStep | None = None,
        halt_on_violation: bool = False,
        items: str | None = None,
    ) -> Iterator[StepResult]: ...


def param_grid(grid: Mapping[str, Sequence[int]] | None) -> list[dict[str, int]]:
    """Every combination of a sweep's values, keys in the order given, the last varying fastest.

    An empty or missing grid gives one empty combination. Every backend orders runs this way: each
    combination in turn, and within it ``runs`` runs with seeds ``seed`` to ``seed + runs - 1``.
    """
    names = list((grid or {}).keys())
    values = [list((grid or {})[n]) for n in names]
    return [dict(zip(names, combo, strict=True)) for combo in itertools.product(*values)]
