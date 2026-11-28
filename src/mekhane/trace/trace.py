"""Run traces as JSON Lines: a header, the step -1 events, then every step's events (section 10)."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mekhane import ENGINE_VERSION
from mekhane.schema.diagram import SCHEMA_VERSION, Diagram
from mekhane.schema.state import State
from mekhane.trace.canonical import canonical_json, diagram_hash, sha256_hex

Event = dict[str, Any]


def make_header(
    diagram: Diagram, *, seed: int, params: Mapping[str, int], backend: str
) -> dict[str, Any]:
    return {
        "kind": "header",
        "schema_version": SCHEMA_VERSION,
        "engine_version": ENGINE_VERSION,
        "diagram_hash": diagram_hash(diagram),
        "seed": seed,
        "params": dict(sorted(params.items())),
        "resolution": diagram.resolution,
        "backend": backend,
    }


def to_jsonl(lines: Iterable[Mapping[str, Any]]) -> str:
    return "".join(canonical_json(dict(line)) + "\n" for line in lines)


@dataclass
class Trace:
    """One run: its header, every event in order, the final state and the number of steps run."""

    header: dict[str, Any]
    events: list[Event] = field(default_factory=list)
    final_state: State | None = None
    steps_run: int = 0

    def lines(self) -> list[dict[str, Any]]:
        return [self.header, *self.events]

    def to_jsonl(self) -> str:
        return to_jsonl(self.lines())

    def to_bytes(self) -> bytes:
        return self.to_jsonl().encode("utf-8")

    @property
    def hash(self) -> str:
        """SHA-256 of the full trace bytes, header included."""
        return sha256_hex(self.to_bytes())

    def write(self, path: str | Path) -> None:
        Path(path).write_bytes(self.to_bytes())


def read_trace(path: str | Path) -> Trace:
    """Read a JSON Lines trace. The final state is not stored in a trace and is left as None."""
    lines = [
        json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line
    ]
    if not lines or lines[0].get("kind") != "header":
        raise ValueError(f"{path}: the first line of a trace must be its header")
    events = lines[1:]
    steps = {e["step"] for e in events if e.get("kind") == "state" and e["step"] >= 0}
    return Trace(header=lines[0], events=events, steps_run=len(steps))


def trace_hash_of_file(path: str | Path) -> str:
    return sha256_hex(Path(path).read_bytes())
