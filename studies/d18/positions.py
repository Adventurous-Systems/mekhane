"""Ways a trace could say where items are (semantics 16.11, decision D18), compared on equal terms.

The engine writes one encoding, `every`, which is D18 as signed off: every `state` event lists each
pool's item ids in pool order and each delay's queue. The other encodings are projections of that
trace, computed here exactly, so they can be measured and replayed without running anything else:

- `initial`: D18 as first drafted. Only the initial state lists positions; a replayer works out the
  rest from the `flow` events, appending the items a flow names to its target in event order.
- `checkpoint-<k>`: `initial`, plus full positions after every k-th step (the later option in
  semantics 16.17).
- `changes`: each state event lists only what arrived where, in arrival order (`arrived` for pools,
  `entered` for delays). What left follows from the flows. Not proposed so far; measured here as the
  obvious lossless candidate.
- `changes-<k>`: `changes`, plus full positions after every k-th step.

`replay` rebuilds the positions after every step from any of them, with no engine, and `seek`
rebuilds one step. The study compares both with the engine's own state.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

Event = dict[str, Any]
Held = dict[str, dict[str, list[str]]]
Queued = dict[str, list[str]]

ENCODINGS: tuple[str, ...] = ("every", "initial", "checkpoint-30", "changes", "changes-30")
PLACES = ("pool", "delay")


@dataclass(frozen=True)
class Positions:
    """Where every live item is: each pool's ids per type in pool order, each delay's queue."""

    held: Held
    queued: Queued


def normalise(
    held: Mapping[str, Mapping[str, Sequence[str]]], queued: Mapping[str, Sequence[str]]
) -> Positions:
    """A copy without empty lists or pools, so that two equal placements compare equal."""
    h = {
        p: {t: list(ids) for t, ids in sorted(row.items()) if ids}
        for p, row in sorted(held.items())
    }
    return Positions(
        {p: row for p, row in h.items() if row},
        {d: list(ids) for d, ids in sorted(queued.items()) if ids},
    )


def positions_of(state: Event) -> Positions:
    return normalise(state.get("held", {}), state.get("queued", {}))


def parse(name: str) -> tuple[str, int]:
    """`changes-30` -> ("changes", 30); `every` -> ("every", 0)."""
    base, _, k = name.partition("-")
    if base not in ("every", "initial", "checkpoint", "changes") or (
        base == "checkpoint" and not k
    ):
        raise ValueError(f"unknown encoding {name!r}")
    return base, int(k) if k else 0


def explicit_arrivals(name: str) -> bool:
    return parse(name)[0] == "changes"


def _full_at(step: int, base: str, k: int) -> bool:
    """Does this encoding list full positions after `step`?"""
    return base == "every" or step < 0 or (k > 0 and (step + 1) % k == 0)


def _strip(state: Event) -> Event:
    return {key: value for key, value in state.items() if key not in ("held", "queued")}


def _removed(flows: Sequence[Event], kinds: Mapping[str, str]) -> dict[str, set[str]]:
    """Ids that left each pool or delay in a step: those named by a flow out of it."""
    out: dict[str, set[str]] = {}
    for f in flows:
        ids = f.get("items")
        if ids and kinds.get(f["from"]) in PLACES:
            out.setdefault(f["from"], set()).update(ids)
    return out


def _arrivals(
    before: Positions, after: Positions, flows: Sequence[Event], kinds: Mapping[str, str]
) -> tuple[dict[str, dict[str, list[str]]], dict[str, list[str]]]:
    """What arrived in each pool and delay, in arrival order, from two consecutive full states.

    Items that stay keep their order and arrivals are appended (D9), so the new list must start with
    the old one less what left. That is checked here, which also checks the engine.
    """
    removed = _removed(flows, kinds)
    arrived: dict[str, dict[str, list[str]]] = {}
    for p in sorted({*before.held, *after.held}):
        gone = removed.get(p, set())
        old_row, new_row = before.held.get(p, {}), after.held.get(p, {})
        for t in sorted({*old_row, *new_row}):
            kept = [i for i in old_row.get(t, []) if i not in gone]
            new = new_row.get(t, [])
            if new[: len(kept)] != kept:
                raise AssertionError(f"pool {p}: items that stayed did not keep their order")
            if len(new) > len(kept):
                arrived.setdefault(p, {})[t] = new[len(kept) :]
    entered: dict[str, list[str]] = {}
    for d in sorted({*before.queued, *after.queued}):
        gone = removed.get(d, set())
        kept = [i for i in before.queued.get(d, []) if i not in gone]
        new = after.queued.get(d, [])
        if new[: len(kept)] != kept:
            raise AssertionError(f"delay {d}: items that stayed did not keep their order")
        if len(new) > len(kept):
            entered[d] = new[len(kept) :]
    return arrived, entered


def encode(events: Sequence[Event], name: str, kinds: Mapping[str, str]) -> list[Event]:
    """The events of an `every` trace (after its header) as encoding `name`."""
    base, k = parse(name)
    if base == "every":
        return list(events)
    out: list[Event] = []
    before: Positions | None = None
    flows: list[Event] = []
    for e in events:
        if e["kind"] != "state" or "held" not in e:
            out.append(e)
            if e["kind"] == "flow":
                flows.append(e)
            continue
        after = positions_of(e)
        if _full_at(e["step"], base, k):
            out.append(e)
        elif base == "changes":
            assert before is not None
            arrived, entered = _arrivals(before, after, flows, kinds)
            lean = _strip(e)
            if arrived:
                lean["arrived"] = arrived
            if entered:
                lean["entered"] = entered
            out.append(lean)
        else:
            out.append(_strip(e))
        before = after
        flows = []
    return out


# ---------------------------------------------------------------- replaying without the engine


class _Board:
    """Mutable positions, changed one step at a time from that step's events."""

    def __init__(self, start: Positions) -> None:
        self.held: Held = {
            p: {t: list(ids) for t, ids in row.items()} for p, row in start.held.items()
        }
        self.queued: Queued = {d: list(ids) for d, ids in start.queued.items()}

    def apply(
        self, flows: Sequence[Event], state: Event, kinds: Mapping[str, str], explicit: bool
    ) -> None:
        for place, gone in _removed(flows, kinds).items():
            if kinds[place] == "pool":
                row = self.held.get(place, {})
                for t in row:
                    row[t] = [i for i in row[t] if i not in gone]
            else:
                self.queued[place] = [i for i in self.queued.get(place, []) if i not in gone]
        if explicit:
            for p, row in state.get("arrived", {}).items():
                for t, ids in row.items():
                    self.held.setdefault(p, {}).setdefault(t, []).extend(ids)
            for d, ids in state.get("entered", {}).items():
                self.queued.setdefault(d, []).extend(ids)
            return
        # Without arrival order in the trace, the best a replayer can do is follow the flow events.
        for f in flows:
            ids = f.get("items")
            if not ids:
                continue
            target = f["to"]
            if kinds.get(target) == "pool":
                self.held.setdefault(target, {}).setdefault(f["type"], []).extend(ids)
            elif kinds.get(target) == "delay":
                self.queued.setdefault(target, []).extend(ids)

    def snapshot(self) -> Positions:
        return normalise(self.held, self.queued)


def _steps(events: Sequence[Event]) -> Iterator[tuple[list[Event], Event]]:
    """Each step's flow events with its state event, in trace order."""
    flows: list[Event] = []
    for e in events:
        if e["kind"] == "flow":
            flows.append(e)
        elif e["kind"] == "state":
            yield flows, e
            flows = []


def replay(
    events: Sequence[Event], name: str, kinds: Mapping[str, str]
) -> list[tuple[int, Positions]]:
    """The positions after every step, rebuilt from the trace alone."""
    explicit = explicit_arrivals(name)
    board: _Board | None = None
    out: list[tuple[int, Positions]] = []
    for flows, state in _steps(events):
        if "held" in state:
            board = _Board(positions_of(state))
        else:
            assert board is not None, "the trace has no initial positions"
            board.apply(flows, state, kinds, explicit)
        out.append((state["step"], board.snapshot()))
    return out


def seek(
    events: Sequence[Event], name: str, kinds: Mapping[str, str], target: int
) -> tuple[Positions, int]:
    """The positions after step `target`, and how many flow events had to be read to get them."""
    explicit = explicit_arrivals(name)
    steps = list(_steps(events))
    at = max(i for i, (_, s) in enumerate(steps) if s["step"] <= target and "held" in s)
    board = _Board(positions_of(steps[at][1]))
    read = 0
    for flows, state in steps[at + 1 :]:
        if state["step"] > target:
            break
        board.apply(flows, state, kinds, explicit)
        read += len(flows)
    return board.snapshot(), read


def reads_per_step(events: Sequence[Event]) -> list[tuple[int, int]]:
    """For each step, how many flow events a replayer must read to show it: those since the last state
    that lists full positions. 0 where the state lists them itself."""
    out: list[tuple[int, int]] = []
    since = 0
    for flows, state in _steps(events):
        since = 0 if "held" in state else since + len(flows)
        out.append((state["step"], since))
    return out


# ---------------------------------------------------------------- comparing with the engine


@dataclass(frozen=True)
class Fidelity:
    """How a replay compares with the engine, step by step."""

    steps: int
    wrong_order: int  # every item in the right place, but some place lists them in the wrong order
    wrong_place: int  # some item in the wrong place
    first_wrong: int | None

    @property
    def exact(self) -> bool:
        return self.wrong_order == 0 and self.wrong_place == 0


def _as_sets(p: Positions) -> tuple[dict[str, dict[str, list[str]]], dict[str, list[str]]]:
    return (
        {pool: {t: sorted(ids) for t, ids in row.items()} for pool, row in p.held.items()},
        {d: sorted(ids) for d, ids in p.queued.items()},
    )


def compare(
    truth: Sequence[tuple[int, Positions]], got: Sequence[tuple[int, Positions]]
) -> Fidelity:
    if [s for s, _ in truth] != [s for s, _ in got]:
        raise AssertionError("the replay and the engine cover different steps")
    order = place = 0
    first: int | None = None
    for (step, want), (_, have) in zip(truth, got, strict=True):
        if want == have:
            continue
        if _as_sets(want) == _as_sets(have):
            order += 1
        else:
            place += 1
        if first is None:
            first = step
    return Fidelity(len(truth), order, place, first)
