"""The compact form of a trace, in which recordings and share links carry item positions.

Decision D18 has every `state` event of a tracked run list where every item is (semantics 16.11). That
is what the engine writes and what a trace hash covers. Repeated in full every step, the lists stop
compressing in a share link at about 1,250 items (`docs/studies/d18-item-positions.md`). The study's
option B keeps the trace as D18 defines it and lets a recording carry it in a lossless compact form,
called `changes` in the study:

- The header, every event other than `state`, and the initial `state` event (step -1) are unchanged.
- Every later `state` event drops `held` and `queued` and lists instead what arrived where in that
  step, in arrival order: `arrived` (pool, type, ids) and `entered` (delay, ids), each only when not
  empty.

What left a pool or a delay follows from the `flow` events of the step: every item a flow out of it
names. Items that stay keep their order and arrivals are appended (D9), so the full lists are rebuilt
exactly. `compact_trace` checks that on the way in, so a trace it accepts always expands to the same
bytes.

Both functions take the kind of every node, by id, because only flows out of pools and delays remove
items.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from mekhane.trace.canonical import canonical_json

Event = dict[str, Any]
Held = dict[str, dict[str, list[str]]]
Queued = dict[str, list[str]]

PLACES = ("pool", "delay")


class CompactError(ValueError):
    """A trace that cannot be put in compact form, or a compact trace that does not expand."""


def node_kinds(diagram: Mapping[str, Any]) -> dict[str, str]:
    """The kind of every node of a diagram, by id, as written in its JSON."""
    out: dict[str, str] = {}
    for node in diagram.get("nodes", ()):
        if isinstance(node, Mapping) and isinstance(node.get("id"), str):
            out[node["id"]] = str(node.get("kind", ""))
    return out


def _split(text: str) -> list[str]:
    if text and not text.endswith("\n"):
        raise CompactError("a trace ends with a newline")
    return text.split("\n")[:-1] if text else []


def _join(lines: Sequence[str]) -> str:
    return "".join(line + "\n" for line in lines)


def _parse(line: str, number: int) -> Event:
    try:
        event = json.loads(line)
    except ValueError:
        raise CompactError(f"line {number} of the trace is not JSON") from None
    if not isinstance(event, dict):
        raise CompactError(f"line {number} of the trace is not an object")
    return event


def _removed(flows: Sequence[Event], kinds: Mapping[str, str]) -> dict[str, set[str]]:
    """Ids that left each pool or delay in a step: those named by a flow out of it."""
    out: dict[str, set[str]] = {}
    for f in flows:
        ids = f.get("items")
        if ids and kinds.get(f.get("from", "")) in PLACES:
            out.setdefault(f["from"], set()).update(ids)
    return out


def _copy_held(held: Mapping[str, Mapping[str, Sequence[str]]]) -> Held:
    return {p: {t: list(ids) for t, ids in row.items()} for p, row in held.items()}


def _tidy(held: Held, queued: Queued) -> tuple[Held, Queued]:
    """As the engine writes them: no empty list, no pool without items."""
    h = {p: {t: ids for t, ids in row.items() if ids} for p, row in held.items()}
    return {p: row for p, row in h.items() if row}, {d: ids for d, ids in queued.items() if ids}


def compact_trace(text: str, kinds: Mapping[str, str]) -> str:
    """The compact form of a trace. A trace that lists no item positions is returned unchanged."""
    lines = _split(text)
    out: list[str] = []
    held: Held | None = None
    queued: Queued = {}
    flows: list[Event] = []
    for number, line in enumerate(lines, start=1):
        if number == 1:
            out.append(line)
            continue
        event = _parse(line, number)
        kind = event.get("kind")
        if kind == "flow":
            flows.append(event)
        if kind != "state" or "held" not in event:
            out.append(line)
            if kind == "state":
                flows = []
            continue
        new_held = _copy_held(event["held"])
        new_queued = {d: list(ids) for d, ids in event.get("queued", {}).items()}
        if held is None:
            out.append(line)  # the initial state event stays whole
        else:
            removed = _removed(flows, kinds)
            arrived: Held = {}
            for p in sorted({*held, *new_held}):
                gone = removed.get(p, set())
                old_row, new_row = held.get(p, {}), new_held.get(p, {})
                for t in sorted({*old_row, *new_row}):
                    kept = [i for i in old_row.get(t, []) if i not in gone]
                    now = new_row.get(t, [])
                    if now[: len(kept)] != kept:
                        raise CompactError(
                            f"line {number}: in pool {p}, items that stayed did not keep their order"
                        )
                    if len(now) > len(kept):
                        arrived.setdefault(p, {})[t] = now[len(kept) :]
            entered: Queued = {}
            for d in sorted({*queued, *new_queued}):
                gone = removed.get(d, set())
                kept = [i for i in queued.get(d, []) if i not in gone]
                now = new_queued.get(d, [])
                if now[: len(kept)] != kept:
                    raise CompactError(
                        f"line {number}: in delay {d}, items that stayed did not keep their order"
                    )
                if len(now) > len(kept):
                    entered[d] = now[len(kept) :]
            lean = {k: v for k, v in event.items() if k not in ("held", "queued")}
            if arrived:
                lean["arrived"] = arrived
            if entered:
                lean["entered"] = entered
            out.append(canonical_json(lean))
        held, queued = new_held, new_queued
        flows = []
    compact = _join(out)
    if expand_trace(compact, kinds) != text:
        raise CompactError("the compact form does not expand to the same trace")
    return compact


def expand_trace(text: str, kinds: Mapping[str, str]) -> str:
    """The full trace, as the engine wrote it, from its compact form. A full trace is returned
    unchanged, so this is safe on either form."""
    lines = _split(text)
    out: list[str] = []
    held: Held | None = None
    queued: Queued = {}
    flows: list[Event] = []
    for number, line in enumerate(lines, start=1):
        if number == 1:
            out.append(line)
            continue
        event = _parse(line, number)
        kind = event.get("kind")
        if kind == "flow":
            flows.append(event)
        if kind != "state":
            out.append(line)
            continue
        if "held" in event:
            held = _copy_held(event["held"])
            queued = {d: list(ids) for d, ids in event.get("queued", {}).items()}
            out.append(line)
        elif held is None:
            if "arrived" in event or "entered" in event:
                raise CompactError(f"line {number}: arrivals before any listing of positions")
            out.append(line)  # a run that lists no items
        else:
            for place, gone in _removed(flows, kinds).items():
                if kinds.get(place) == "pool":
                    row = held.get(place, {})
                    for t in row:
                        row[t] = [i for i in row[t] if i not in gone]
                else:
                    queued[place] = [i for i in queued.get(place, []) if i not in gone]
            for p, row in event.get("arrived", {}).items():
                for t, ids in row.items():
                    held.setdefault(p, {}).setdefault(t, []).extend(ids)
            for d, ids in event.get("entered", {}).items():
                queued.setdefault(d, []).extend(ids)
            held, queued = _tidy(held, queued)
            full = {k: v for k, v in event.items() if k not in ("arrived", "entered")}
            full["held"] = _copy_held(held)
            full["queued"] = {d: list(ids) for d, ids in queued.items()}
            out.append(canonical_json(full))
        flows = []
    return _join(out)
