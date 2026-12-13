"""Recordings: a run that can be shared, replayed without the engine, and checked by re-running it.

A recording holds the project (diagram and editor layout), the seed, parameters and per-step inputs that
drove the run, the run trace as canonical JSON Lines, and the trace's SHA-256 (docs/BUILD_PLAN.md,
section 9). From version 2 the trace is stored in its compact form (`mekhane.trace.compact`), which
lists item positions as arrivals; the hash is always that of the full trace, as the engine writes it. The trace is produced here, by the engine, so its bytes are exactly the engine's. Because a
run is deterministic, anyone holding the recording can re-run it and compare.

A recording may also carry a session log: timestamped human actions, with the role that acted. It has
its own SHA-256 and never changes the trace. A session log is accepted only with the consent that covers
it: workshop details and consent events, under a known wording (docs/ethics/session-logging.md).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from mekhane import ENGINE_VERSION
from mekhane.ethics import consent_text, known_versions
from mekhane.runners.native import NativeRunner
from mekhane.schema.diagram import Id
from mekhane.trace.canonical import canonical_json, sha256_hex
from mekhane.trace.compact import CompactError, compact_trace, expand_trace, node_kinds
from mekhane.trace.trace import to_jsonl

PROJECT_FORMAT = "mekhane-project"
RECORDING_FORMAT = "mekhane-recording"
# Version 1 stores the full trace. Version 2 stores its compact form (the D18 study's option B, the
# owner's decision of 13 December 2026); both are read.
RECORDING_VERSION: Literal[2] = 2


class RunSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    seed: StrictInt = 0
    params: dict[str, StrictInt] = Field(default_factory=dict)
    inputs: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    steps: StrictInt = Field(ge=0)
    # The run's override of the diagram's `items` field, when it has one (semantics 16.12).
    items: Literal["tracked", "counted"] | None = None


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


class Workshop(BaseModel):
    """The details the consent wording names; entered by the facilitator. ``purpose`` chooses the
    wording: ``internal`` now, ``research`` once the ethics process is bolted on, which also needs the
    ethics ``approval`` reference."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    purpose: Literal["internal", "research"] = "internal"
    title: str = Field(min_length=1, max_length=200)
    organiser: str = Field(min_length=1, max_length=200)
    contact: str = Field(min_length=1, max_length=200)
    approval: str = Field(default="", max_length=200)
    withdrawal_deadline: str = Field(default="", max_length=100)
    retention_date: str = Field(default="", max_length=100)


class ConsentEvent(BaseModel):
    """A role's grant or withdrawal of consent, with the fingerprint of the wording it was shown."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    at: str = Field(min_length=1, max_length=40)
    role: str = Field(min_length=1, max_length=100)
    event: Literal["grant", "withdraw"]
    text_hash: str = Field(min_length=64, max_length=64)
    items: list[Literal["log", "replay", "share", "quote"]] = Field(default_factory=list)
    team: bool = False


class ConsentError(ValueError):
    """A session log that its consent events do not cover. ``problems`` lists every problem."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


def consent_hash(workshop: Workshop | None, events: Sequence[ConsentEvent]) -> str | None:
    """SHA-256 over the workshop details and the consent events, as canonical JSON Lines."""
    if workshop is None and not events:
        return None
    lines: list[dict[str, Any]] = [
        {"workshop": workshop.model_dump(mode="json") if workshop else None}
    ]
    lines.extend(e.model_dump(mode="json") for e in events)
    return sha256_hex(to_jsonl(lines).encode("utf-8"))


def _time(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def consent_problems(
    session: Sequence[SessionEntry], workshop: Workshop | None, events: Sequence[ConsentEvent]
) -> list[str]:
    """Every way the consent events fail to cover the session log; empty when they cover it.

    Rules (docs/ethics/session-logging.md, part 3): each event uses a known wording and agrees to its
    required statements; each logged action's role has, at or before the action, a latest event that
    is a grant; a role whose latest event is a withdrawal has no logged actions; workshop details are
    present whenever there is consent or a log.
    """
    problems: list[str] = []
    if (session or events) and workshop is None:
        problems.append("the workshop details are missing")
    if workshop is not None and workshop.purpose == "research" and not workshop.approval.strip():
        problems.append("a research session needs the ethics approval reference")
    versions = known_versions()
    timed: list[tuple[datetime, ConsentEvent]] = []
    for i, e in enumerate(events):
        known = versions.get(e.text_hash)
        if known is None:
            problems.append(
                f"consent event {i + 1} ({e.role}) uses a wording this tool does not know"
            )
            continue
        purpose, version = known
        if workshop is not None and purpose != workshop.purpose:
            problems.append(
                f"consent event {i + 1} ({e.role}) uses the {purpose} wording,"
                f" but the session's purpose is {workshop.purpose}"
            )
        text = consent_text(purpose, version)
        keys = {item["key"] for item in text["items"]}
        required = {item["key"] for item in text["items"] if item["required"]}
        if e.event == "grant" and not required <= set(e.items):
            missing = ", ".join(sorted(required - set(e.items)))
            problems.append(
                f"consent event {i + 1} ({e.role}) lacks the required statements: {missing}"
            )
        if not set(e.items) <= keys:
            problems.append(f"consent event {i + 1} ({e.role}) names statements the wording lacks")
        when = _time(e.at)
        if when is None:
            problems.append(f"consent event {i + 1} ({e.role}) has a time that is not ISO 8601")
            continue
        timed.append((when, e))
    timed.sort(key=lambda pair: pair[0])
    latest: dict[str, ConsentEvent] = {}
    for _, e in timed:
        latest[e.role] = e
    for i, entry in enumerate(session):
        when = _time(entry.at)
        if when is None:
            problems.append(f"logged action {i + 1} has a time that is not ISO 8601")
            continue
        before = [e for t, e in timed if e.role == entry.role and t <= when]
        if not before or before[-1].event != "grant":
            problems.append(
                f"logged action {i + 1} by role '{entry.role}' at {entry.at} is not covered by a grant"
            )
    for role, e in sorted(latest.items()):
        if e.event == "withdraw" and any(entry.role == role for entry in session):
            problems.append(
                f"role '{role}' withdrew consent, but its logged actions are still here"
            )
    return problems


def shareable(session: Sequence[SessionEntry], events: Sequence[ConsentEvent]) -> bool:
    """True when every role in the log granted 'share' in its latest consent event."""
    timed = [(t, e) for e in events if (t := _time(e.at)) is not None]
    timed.sort(key=lambda pair: pair[0])
    latest: dict[str, ConsentEvent] = {}
    for _, e in timed:
        latest[e.role] = e
    roles = {entry.role for entry in session}
    return all(r in latest and "share" in latest[r].items for r in roles)


class Recording(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    format: Literal["mekhane-recording"] = "mekhane-recording"
    version: Literal[1, 2] = RECORDING_VERSION
    title: str = ""
    project: dict[str, Any]
    run: RunSpec
    trace: str
    trace_hash: str
    session: list[SessionEntry] = Field(default_factory=list)
    session_hash: str | None = None
    workshop: Workshop | None = None
    consent: list[ConsentEvent] = Field(default_factory=list)
    consent_hash: str | None = None

    def full_trace(self) -> str:
        """The trace as the engine wrote it: the stored trace, expanded in version 2. Raises
        `CompactError` when a version 2 trace does not expand."""
        if self.version == 1:
            return self.trace
        return expand_trace(self.trace, _kinds(self.project))

    def to_json(self) -> dict[str, Any]:
        data: dict[str, Any] = self.model_dump(mode="json", by_alias=True)
        if self.run.items is None:
            del data["run"]["items"]  # so a recording without the override is written as before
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
    """``ok`` when nothing was altered: the stored trace matches its hash, a fresh run reproduces it,
    and the session log and consent records match theirs. ``consent_ok`` says separately whether the
    consent records cover the session log, and ``shareable`` whether every logged role agreed to wider
    sharing."""

    ok: bool
    trace_hash: str
    stored_trace_hash: str
    recomputed_hash: str
    first_difference: Difference | None
    # The engine that made the recording, and whether this one is another version. A run that an
    # older engine recorded verifies when everything but that field of the header matches (D19);
    # ``recomputed_hash`` is then taken with the recorded version in place.
    recorded_engine_version: str | None = None
    engine_version_differs: bool = False
    session_ok: bool = True
    consent_ok: bool = True
    consent_problems: list[str] = field(default_factory=list)
    shareable: bool = True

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
            "engine_version": ENGINE_VERSION,
            "recorded_engine_version": self.recorded_engine_version,
            "engine_version_differs": self.engine_version_differs,
            "session_ok": self.session_ok,
            "consent_ok": self.consent_ok,
            "consent_problems": list(self.consent_problems),
            "shareable": self.shareable,
        }


def as_project(data: Mapping[str, Any]) -> dict[str, Any]:
    """Accept an editor project file or a bare diagram, and return a project."""
    if data.get("format") == PROJECT_FORMAT:
        return dict(data)
    return {"format": PROJECT_FORMAT, "version": 1, "diagram": dict(data), "layout": {}}


def _kinds(project: Mapping[str, Any]) -> dict[str, str]:
    diagram = project.get("diagram")
    return node_kinds(diagram) if isinstance(diagram, Mapping) else {}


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
            items=run.items,
        )
        .trace
    )
    return trace.to_jsonl()


def _header_of(trace: str) -> dict[str, Any]:
    first = trace.split("\n", 1)[0]
    try:
        header = json.loads(first)
    except ValueError:
        return {}
    return header if isinstance(header, dict) else {}


def _as_recorded(fresh: str, recorded_version: object) -> str:
    """A fresh trace with the recorded engine version in its header, for comparison (D19)."""
    header = _header_of(fresh)
    if not header or not isinstance(recorded_version, str):
        return fresh
    rest = fresh.split("\n", 1)[1] if "\n" in fresh else ""
    return canonical_json({**header, "engine_version": recorded_version}) + "\n" + rest


def make_recording(
    project: Mapping[str, Any],
    *,
    steps: int,
    seed: int = 0,
    params: Mapping[str, int] | None = None,
    inputs: Mapping[str, Sequence[Any]] | Mapping[int, Sequence[Any]] | None = None,
    title: str = "",
    session: Sequence[SessionEntry | Mapping[str, Any]] = (),
    workshop: Workshop | Mapping[str, Any] | None = None,
    consent: Sequence[ConsentEvent | Mapping[str, Any]] = (),
    items: Literal["tracked", "counted"] | None = None,
) -> Recording:
    """Run the project's diagram and record it. Raises `DiagramError` or `InputError` as a run would,
    and `ConsentError` if the consent events do not cover the session log."""
    proj = as_project(project)
    spec = RunSpec(
        seed=seed,
        params=dict(params or {}),
        inputs={str(k): list(v) for k, v in sorted(_inputs_by_step(inputs or {}).items())},
        steps=steps,
        items=items,
    )
    trace = _run_trace(proj, spec)
    entries = [
        e if isinstance(e, SessionEntry) else SessionEntry.model_validate(e) for e in session
    ]
    details = (
        workshop
        if isinstance(workshop, Workshop) or workshop is None
        else Workshop.model_validate(workshop)
    )
    events = [e if isinstance(e, ConsentEvent) else ConsentEvent.model_validate(e) for e in consent]
    problems = consent_problems(entries, details, events)
    if problems:
        raise ConsentError(problems)
    return Recording(
        title=title,
        project=proj,
        run=spec,
        trace=compact_trace(trace, _kinds(proj)),
        trace_hash=sha256_hex(trace.encode("utf-8")),
        session=entries,
        session_hash=session_hash(entries),
        workshop=details,
        consent=events,
        consent_hash=consent_hash(details, events),
    )


def verify_recording(recording: Recording | Mapping[str, Any]) -> Verification:
    """Check the stored hash against the stored trace, then re-run and compare line by line."""
    rec = recording if isinstance(recording, Recording) else Recording.model_validate(recording)
    try:
        kept = rec.full_trace()
    except CompactError:
        kept = rec.trace  # it does not expand, so its hash cannot match
    stored = sha256_hex(kept.encode("utf-8"))
    fresh = _run_trace(rec.project, rec.run)
    recorded_version = _header_of(kept).get("engine_version")
    differs = isinstance(recorded_version, str) and recorded_version != ENGINE_VERSION
    if differs:
        # D19: an older engine's recording verifies when only the header's engine version differs.
        fresh = _as_recorded(fresh, recorded_version)
    recomputed = sha256_hex(fresh.encode("utf-8"))
    first: Difference | None = None
    if fresh != kept:
        old_lines = kept.splitlines()
        new_lines = fresh.splitlines()
        for i in range(max(len(old_lines), len(new_lines))):
            old = old_lines[i] if i < len(old_lines) else None
            new = new_lines[i] if i < len(new_lines) else None
            if old != new:
                first = Difference(line=i + 1, expected=old, actual=new)
                break
    session_ok = session_hash(rec.session) == rec.session_hash
    consent_intact = consent_hash(rec.workshop, rec.consent) == rec.consent_hash
    problems = consent_problems(rec.session, rec.workshop, rec.consent)
    if not consent_intact:
        problems.insert(0, "the consent records do not match their stored hash")
    ok = stored == rec.trace_hash and recomputed == rec.trace_hash and session_ok and consent_intact
    return Verification(
        ok=ok,
        session_ok=session_ok,
        consent_ok=not problems,
        consent_problems=problems,
        shareable=shareable(rec.session, rec.consent),
        trace_hash=rec.trace_hash,
        stored_trace_hash=stored,
        recomputed_hash=recomputed,
        first_difference=first,
        recorded_engine_version=recorded_version if isinstance(recorded_version, str) else None,
        engine_version_differs=differs,
    )
