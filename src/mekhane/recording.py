"""Recordings: a run that can be shared, replayed without the engine, and checked by re-running it.

A recording holds the project (diagram and editor layout), the seed, parameters and per-step inputs that
drove the run, the run trace as canonical JSON Lines, and the trace's SHA-256 (docs/BUILD_PLAN.md,
section 9). The trace is produced here, by the engine, so its bytes are exactly the engine's. Because a
run is deterministic, anyone holding the recording can re-run it and compare.

A recording may also carry a session log: timestamped human actions, with the role that acted. It has
its own SHA-256 and never changes the trace.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from mekhane.runners.native import NativeRunner
from mekhane.schema.diagram import Id
from mekhane.trace.canonical import sha256_hex
from mekhane.trace.trace import to_jsonl

PROJECT_FORMAT = "mekhane-project"
RECORDING_FORMAT = "mekhane-recording"


class RunSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    seed: StrictInt = 0
    params: dict[str, StrictInt] = Field(default_factory=dict)
    inputs: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    steps: StrictInt = Field(ge=0)


class SessionEntry(BaseModel):
    """One human action: when, by which role, at which step, and what (docs/BUILD_PLAN.md, section 9)."""

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    at: str = Field(min_length=1, max_length=40)
    role: str = Field(default="", max_length=100)
    step: StrictInt = Field(ge=0)
    action: Literal["click", "set", "param", "step", "play", "pause", "reset"]
    node: Id | None = None
    register_: Id | None = Field(default=None, alias="register")
    param: Id | None = None
    value: StrictInt | None = None


def session_hash(entries: Sequence[SessionEntry]) -> str | None:
    """SHA-256 of the log as canonical JSON Lines, or None for an empty log."""
    if not entries:
        return None
    lines = [e.model_dump(mode="json", exclude_none=True, by_alias=True) for e in entries]
    return sha256_hex(to_jsonl(lines).encode("utf-8"))


class Recording(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    format: Literal["mekhane-recording"] = "mekhane-recording"
    version: Literal[1] = 1
    title: str = ""
    project: dict[str, Any]
    run: RunSpec
    trace: str
    trace_hash: str
    session: list[SessionEntry] = Field(default_factory=list)
    session_hash: str | None = None

    def to_json(self) -> dict[str, Any]:
        data: dict[str, Any] = self.model_dump(mode="json", by_alias=True)
        data["session"] = [
            e.model_dump(mode="json", exclude_none=True, by_alias=True) for e in self.session
        ]
        return data


@dataclass(frozen=True)
class Difference:
    line: int  # 1-based line of the trace, the header being line 1
    expected: str | None
    actual: str | None


@dataclass(frozen=True)
class Verification:
    """``ok`` when the stored hash matches the stored trace and a fresh run reproduces it."""

    ok: bool
    trace_hash: str
    stored_trace_hash: str
    recomputed_hash: str
    first_difference: Difference | None
    session_ok: bool = True

    def to_json(self) -> dict[str, Any]:
        diff = self.first_difference
        return {
            "ok": self.ok,
            "trace_hash": self.trace_hash,
            "stored_trace_hash": self.stored_trace_hash,
            "recomputed_hash": self.recomputed_hash,
            "first_difference": None
            if diff is None
            else {"line": diff.line, "expected": diff.expected, "actual": diff.actual},
            "session_ok": self.session_ok,
        }


def as_project(data: Mapping[str, Any]) -> dict[str, Any]:
    """Accept an editor project file or a bare diagram, and return a project."""
    if data.get("format") == PROJECT_FORMAT:
        return dict(data)
    return {"format": PROJECT_FORMAT, "version": 1, "diagram": dict(data), "layout": {}}


def _inputs_by_step(
    inputs: Mapping[str, Sequence[Any]] | Mapping[int, Sequence[Any]],
) -> dict[int, list[Any]]:
    return {int(k): list(v) for k, v in inputs.items()}


def _run_trace(project: Mapping[str, Any], run: RunSpec) -> str:
    trace = (
        NativeRunner()
        .run(
            project["diagram"],
            steps=run.steps,
            seed=run.seed,
            params=run.params or None,
            inputs=_inputs_by_step(run.inputs),
        )
        .trace
    )
    return trace.to_jsonl()


def make_recording(
    project: Mapping[str, Any],
    *,
    steps: int,
    seed: int = 0,
    params: Mapping[str, int] | None = None,
    inputs: Mapping[str, Sequence[Any]] | Mapping[int, Sequence[Any]] | None = None,
    title: str = "",
    session: Sequence[SessionEntry | Mapping[str, Any]] = (),
) -> Recording:
    """Run the project's diagram and record it. Raises `DiagramError` or `InputError` as a run would."""
    proj = as_project(project)
    spec = RunSpec(
        seed=seed,
        params=dict(params or {}),
        inputs={str(k): list(v) for k, v in sorted(_inputs_by_step(inputs or {}).items())},
        steps=steps,
    )
    trace = _run_trace(proj, spec)
    entries = [
        e if isinstance(e, SessionEntry) else SessionEntry.model_validate(e) for e in session
    ]
    return Recording(
        title=title,
        project=proj,
        run=spec,
        trace=trace,
        trace_hash=sha256_hex(trace.encode("utf-8")),
        session=entries,
        session_hash=session_hash(entries),
    )


def verify_recording(recording: Recording | Mapping[str, Any]) -> Verification:
    """Check the stored hash against the stored trace, then re-run and compare line by line."""
    rec = recording if isinstance(recording, Recording) else Recording.model_validate(recording)
    stored = sha256_hex(rec.trace.encode("utf-8"))
    fresh = _run_trace(rec.project, rec.run)
    recomputed = sha256_hex(fresh.encode("utf-8"))
    first: Difference | None = None
    if fresh != rec.trace:
        old_lines = rec.trace.splitlines()
        new_lines = fresh.splitlines()
        for i in range(max(len(old_lines), len(new_lines))):
            old = old_lines[i] if i < len(old_lines) else None
            new = new_lines[i] if i < len(new_lines) else None
            if old != new:
                first = Difference(line=i + 1, expected=old, actual=new)
                break
    session_ok = session_hash(rec.session) == rec.session_hash
    ok = stored == rec.trace_hash and recomputed == rec.trace_hash and session_ok
    return Verification(
        ok=ok,
        session_ok=session_ok,
        trace_hash=rec.trace_hash,
        stored_trace_hash=stored,
        recomputed_hash=recomputed,
        first_difference=first,
    )
