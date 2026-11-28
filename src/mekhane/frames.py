"""Results as a pandas data frame. Needs the optional extra: ``pip install mekhane[frames]``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from mekhane.runners.protocol import RunResult

if TYPE_CHECKING:
    import pandas as pd


def to_frame(result: RunResult) -> pd.DataFrame:
    """One row per run and step (step -1 is the initial state), with columns ``run``, ``seed``,
    ``step``, one column per pool total, one per pool and type as ``pool.type``, and one per register."""
    try:
        import pandas as pd
    except ImportError as missing:  # pragma: no cover - exercised only without the extra
        raise ImportError("to_frame needs pandas: install mekhane[frames]") from missing
    rows: list[dict[str, Any]] = []
    for run, trace in enumerate(result.traces):
        for e in trace.events:
            if e["kind"] != "state":
                continue
            row: dict[str, Any] = {"run": run, "seed": trace.header["seed"], "step": e["step"]}
            for pool, held in e["amounts"].items():
                row[pool] = sum(held.values())
                for rtype, amount in held.items():
                    row[f"{pool}.{rtype}"] = amount
            row.update(e["registers"])
            rows.append(row)
    frame = pd.DataFrame(rows)
    type_columns = [c for c in frame.columns if "." in str(c)]
    frame[type_columns] = frame[type_columns].fillna(0).astype("int64")
    return frame
