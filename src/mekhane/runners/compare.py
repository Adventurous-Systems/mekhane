"""Comparing results from different backends: phase 2's acceptance test (docs/PLAN.md)."""

from __future__ import annotations

from mekhane.runners.protocol import RunResult


def differences(a: RunResult, b: RunResult) -> list[str]:
    """Every way two results differ, run by run: header fields other than the backend, the events
    after the header, and the final state. An empty list means the backends agree."""
    out: list[str] = []
    if len(a.traces) != len(b.traces):
        return [f"{len(a.traces)} runs against {len(b.traces)}"]
    for i, (ta, tb) in enumerate(zip(a.traces, b.traces, strict=True)):
        ha = {k: v for k, v in ta.header.items() if k != "backend"}
        hb = {k: v for k, v in tb.header.items() if k != "backend"}
        if ha != hb:
            out.append(f"run {i}: headers differ: {ha} against {hb}")
        if ta.events != tb.events:
            n = next(
                (j for j, (x, y) in enumerate(zip(ta.events, tb.events, strict=False)) if x != y),
                min(len(ta.events), len(tb.events)),
            )
            out.append(f"run {i}: events differ from event {n}")
        sa = ta.final_state.to_json() if ta.final_state else None
        sb = tb.final_state.to_json() if tb.final_state else None
        if sa != sb:
            out.append(f"run {i}: final states differ: {sa} against {sb}")
    return out
