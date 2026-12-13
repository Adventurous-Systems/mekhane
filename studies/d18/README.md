# D18 study: how a trace lists where items are

A differential case study of decision D18 (`docs/semantics.md` 16.11). The question: how should a
trace say where every item is, so that a replay without the engine shows the right items in the right
order, at a cost a recording can carry? The findings are in
[`docs/studies/d18-item-positions.md`](../../docs/studies/d18-item-positions.md).

## The encodings

| Encoding | Each state event after the first lists | Status |
| --- | --- | --- |
| `every` | Every pool's item ids in order, and every delay's queue | What the engine writes: D18 as signed off |
| `initial` | No positions; a replayer follows the flow events | D18 as first drafted |
| `checkpoint-30` | As `initial`, with full positions after every 30th step | The later option of semantics 16.17 |
| `changes` | Only what arrived where, in arrival order | Not proposed; the obvious lossless candidate |
| `changes-30` | As `changes`, with full positions after every 30th step | Not proposed |

Every encoding keeps the initial state event whole, with the full record of every item.

The engine writes `every` only. Recordings carry `changes` since 13 December 2026, when the owner chose the study's option B (recording format 2, `src/mekhane/trace/compact.py`). The others are computed from its trace by `positions.py`, exactly:
nothing is lost or estimated in the projection, so the study measures the encodings themselves, not a
second implementation of the engine. `positions.py` also replays each encoding with no engine, as an
editor or another tool would, and compares the result with the engine's own state after every step.

## The models

`workloads.py` builds five schema 0.2 diagrams for any number of items: `disassembly` (a gate fills
one pool through three connections), `logistics` (a delay and a lossy random gate), `stock` (a large
store issuing one item a step), `tokenise` (a one-to-one converter) and `exchange` (every item moves
every step). Item ids are 22-character IFC GlobalIds by default.

## Running it

```sh
uv run python studies/d18/run.py --quick                    # small sizes, about a second
uv run python studies/d18/run.py --out studies/d18          # the reported matrix, a few minutes
uv run python studies/d18/run.py --workloads stock --items 20000 --steps 730 --ids short --no-xz
```

`--out` writes `results.json` (every measure, with the engine version and machine) and `results.md`
(the table). Sizes, link lengths, fidelity and events read are the same on every machine; times are
not.

`tests/test_d18_study.py` keeps the study honest: every lossless encoding must rebuild the engine's
positions exactly on every item conformance case and every model, and the drafted encoding must keep
failing where the study says it fails.
