"""Runners: the protocol, the native runner, and lookup through the ``mekhane.runners`` entry points."""

from __future__ import annotations

from importlib.metadata import entry_points

from mekhane.runners.native import NativeRunner
from mekhane.runners.protocol import Runner, RunResult, StepResult


def available_runners() -> list[str]:
    return sorted(ep.name for ep in entry_points(group="mekhane.runners"))


def get_runner(name: str = "native") -> Runner:
    """Instantiate the runner registered under ``name`` in the ``mekhane.runners`` entry-point group."""
    if name == "native":
        return NativeRunner()
    for ep in entry_points(group="mekhane.runners"):
        if ep.name == name:
            runner: Runner = ep.load()()
            return runner
    raise LookupError(f"no runner named '{name}'; installed: {', '.join(available_runners())}")


__all__ = ["NativeRunner", "RunResult", "Runner", "StepResult", "available_runners", "get_runner"]
