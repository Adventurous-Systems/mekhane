"""Hooks: how outside systems feed a simulation and read its results (docs/PLAN.md, "Hooks").

Two of the four hook groups named in docs/PLAN.md are defined here, because the TRACE and CryptoTwin
packages need them:

- a **source** brings outside state in: initial pool amounts and parameter values for a diagram;
- a **sink** sends results out: it turns a run trace into events shaped for another system.

Hook packages register under the entry-point groups ``mekhane.sources`` and ``mekhane.sinks``. The core
imports no hook package; it only defines these protocols and applies a source to a diagram.
"""

from __future__ import annotations

from collections.abc import Mapping
from importlib.metadata import entry_points
from typing import Any, Protocol

from mekhane.schema.diagram import Diagram, PoolNode
from mekhane.schema.structure import DiagramError, Issue, parse_diagram
from mekhane.trace.trace import Trace

SOURCE_GROUP = "mekhane.sources"
SINK_GROUP = "mekhane.sinks"


class Source(Protocol):
    """Outside state in. Every pool or parameter it names must exist in the diagram it is applied to."""

    name: str

    def initial_amounts(self) -> Mapping[str, Mapping[str, int]]:
        """Pool id to resource type to amount. Pools it does not name keep their initial amounts."""
        ...

    def params(self) -> Mapping[str, int]:
        """Parameter values that override the diagram's."""
        ...


class Sink(Protocol):
    """Results out. Pure: it reads a trace and returns events for another system; it sends nothing."""

    name: str

    def translate(self, trace: Trace) -> list[dict[str, Any]]: ...


def apply_source(diagram: Mapping[str, Any] | Diagram, source: Source) -> Diagram:
    """A copy of the diagram whose pool initials and parameters come from ``source``.

    Raises `DiagramError` if the source names a pool or parameter the diagram does not have.
    """
    parsed = parse_diagram(diagram)
    data = parsed.to_json()
    amounts = source.initial_amounts()
    overrides = source.params()
    issues: list[Issue] = []
    pools = {n.id for n in parsed.nodes if isinstance(n, PoolNode)}
    for pool in sorted(amounts):
        if pool not in pools:
            issues.append(
                Issue(f"source.{source.name}", f"names pool '{pool}', which the diagram lacks")
            )
    for name in sorted(overrides):
        if name not in parsed.params:
            issues.append(
                Issue(f"source.{source.name}", f"names parameter '{name}', which the diagram lacks")
            )
    if issues:
        raise DiagramError(issues)
    for node in data["nodes"]:
        if node["kind"] == "pool" and node["id"] in amounts:
            # An initial amount above the pool's max is rejected by parse_diagram below.
            node["initial"] = {t: a for t, a in sorted(amounts[node["id"]].items()) if a != 0}
    data["params"] = {**data["params"], **dict(overrides)}
    return parse_diagram(data)


def load_hook(group: str, name: str) -> Any:
    """Load the hook registered as ``name`` in an entry-point group and return the object it names."""
    for ep in entry_points(group=group):
        if ep.name == name:
            return ep.load()
    installed = ", ".join(sorted(ep.name for ep in entry_points(group=group))) or "none"
    raise LookupError(f"no hook '{name}' in {group}; installed: {installed}")


def available_hooks(group: str) -> list[str]:
    return sorted(ep.name for ep in entry_points(group=group))
