# D18 study: how a trace lists where items are

29 November 2026. Engine 0.2.0. Harness, models and raw results: [`studies/d18`](../../studies/d18/README.md).

**Answer.** Keep D18 as signed off in the engine. Every alternative that lists less is either lossy or
makes a replay rebuild history. But D18's trace stops fitting in a share link at about 1,250 items over
a year of daily steps. Add a lossless transport encoding, `changes`, for recordings and share links;
that keeps links within the limit to 5,000 items and beyond.

**Decided.** The owner chose option B on 13 December 2026. It was built the same day as recording
format 2 (`mekhane.trace.compact`; `docs/BUILD_PLAN.md` section 9). The engine's trace and D18 are
unchanged.

## The question

Decision D18 chose to list every item's position in every `state` event. The draft had listed
positions only in the initial state, leaving a replayer to follow the flow events. The owner asked
for the options to be compared and measured.

| Encoding | Each state event after the first lists | Where it comes from |
| --- | --- | --- |
| `every` | Every pool's item ids in order, and every delay's queue | D18 as signed off; what the engine writes |
| `initial` | No positions; a replayer follows the flow events | D18 as first drafted |
| `checkpoint-30` | As `initial`, plus full positions after every 30th step | Semantics 16.17, "list positions less often" |
| `changes` | Only what arrived where, in order of arrival | Not proposed before; the obvious lossless candidate |
| `changes-30` | As `changes`, plus full positions after every 30th step | Not proposed before |

## Method

Each model is recorded once by the engine, which writes `every`. The other encodings are projected
from that trace exactly. Each encoding is then replayed with no engine, as the editor or another tool
would replay it. The replay is compared with the engine's own state after every step: this is the
differential part. Alongside, the study measures size, share-link length and the cost of showing one
step.

- Models (`studies/d18/workloads.py`):
  - `disassembly`: a gate grades a building's elements into one pool through three connections.
  - `logistics`: loads pass through a delay to a lossy random gate.
  - `stock`: a store issues one element a step.
  - `tokenise`: a one-to-one converter.
  - `exchange`: every item moves every step.
- Sizes and ids: 100, 1,000 and 5,000 items, 365 daily steps, 22-character IFC GlobalIds. A sweep of
  `disassembly` adds sizes 250 to 5,000.
- Share link: as the editor builds it. The recording's JSON is compressed with raw deflate and
  base64url-encoded, and measured against the editor's limit of 1.5 million characters
  (`web/src/lib/share.js`).
- Size of a file: raw, with deflate, and with xz as a reference for a compressor with a long window.

Sizes, link lengths, fidelity and events read are the same on every machine. Times come from Python
on the build machine, not from a browser.

## Findings

### 1. The drafted encoding loses the order of items

| Model | `every` | `initial` | `checkpoint-30` | `changes` | `changes-30` |
| --- | --- | --- | --- | --- | --- |
| `disassembly`, 5,000 items | exact | 250 of 366 states in the wrong order | 242 of 366 in the wrong order | exact | exact |
| the other four models, every size | exact | exact | exact | exact | exact |
| the 29 item conformance cases that run tracked | exact | not run | not run | exact | exact |

The draft said that positions "follow from the initial state event and the flow and loss events", so
that "a replay needs nothing else". That is false whenever a gate fills one pool through several
connections in a step. Each flow event lists its own items, so the order in which the gate dealt them
between connections is lost.

- Every item still ends up in the right pool. Only the order within the pool is wrong, and that
  order decides which items a later connection takes.
- Checkpoints repair the order only at the checkpoint.
- The owner's choice of the alternative for D18 avoided a real defect.
- `tests/test_d18_study.py` pins both results: the lossless encodings are exact, and the draft fails
  where described.

### 2. D18's trace stops fitting in a share link at about 1,250 items

`disassembly` over 365 steps with IFC ids. Share-link length in millions of characters; the limit is
1.5.

| Items | `every` | `changes` | `changes-30` |
| ---: | ---: | ---: | ---: |
| 250 | 0.04 | 0.02 | 0.02 |
| 500 | 0.09 | 0.05 | 0.06 |
| 1,000 | 0.20 | 0.11 | 0.15 |
| 1,250 | 1.26 | 0.14 | 0.22 |
| 1,500 | **11.1** | 0.17 | 0.53 |
| 2,000 | **14.9** | 0.23 | 0.70 |
| 3,000 | **22.7** | 0.34 | 1.07 |
| 5,000 | **39.0** | 0.56 | **1.82** |

The break is the deflate window. Deflate finds repeats only within the last 32 KB. Once one state's
list of a pool's ids is longer than that, the same list repeated in the next state stops compressing.

- In the trace file an IFC id takes about 25 bytes, which puts the break near 1,300 ids.
- In a share link it comes sooner. The trace is a string inside the recording's JSON, so every quote
  is escaped, and an id takes about 27 bytes. That puts the break near 1,200 ids, as measured: the
  link is already six times longer at 1,250 items than at 1,000.

- Below the break, `every` compresses 60-fold. Above it, barely: 40.9 MB to 29.1 MB at 5,000 items.
- Short ids (`b0` to `b5999`) move the break, but not far: the link fits at 3,000 items and does not
  at 4,000 (measured with `--ids short`).
- Checkpoints hit the same wall at each checkpoint, so `changes-30` exceeds the limit at 5,000 items.

### 3. With a long-window compressor, the encodings cost the same

At 5,000 items, xz compresses every encoding of the four quieter models to 0.11–0.16 MB. `every` comes
out within 0.03 MB of `changes`. The encodings carry the same information and differ only in
repetition. So the cost of D18 is in raw size, in memory, in parse time, and in links built with
deflate. It is not in information.

| 5,000 items, 365 steps | `every` | `initial` | `checkpoint-30` | `changes` | `changes-30` |
| --- | ---: | ---: | ---: | ---: | ---: |
| Trace, MB (four quieter models) | 40.9–46.4 | 0.7–1.2 | 2.2–2.6 | 0.7–1.5 | 2.2–2.9 |
| With deflate, MB | 29.1–32.6 | 0.20–0.31 | 1.25–1.33 | 0.20–0.32 | 1.26–1.34 |
| With xz, MB | 0.13–0.16 | 0.11–0.14 | 0.11–0.15 | 0.11–0.14 | 0.12–0.15 |
| Share link, M characters | 39.0–43.7 | 0.41–0.55 | 1.81–1.92 | 0.41–0.56 | 1.82–1.94 |
| Parse time, s | 0.20–0.23 | 0.01–0.13 | 0.01–0.03 | 0.01–0.02 | 0.01–0.07 |

Browsers compress natively only with gzip and deflate as far as I know, so xz in the editor would
need a library [CONFIRM].

### 4. The cost of showing one step stays small

The worst step is the one furthest from a full listing of positions. Showing it means reading every
flow event since that listing:

- `every`: none.
- `changes`: up to 1,750 flow events at 5,000 items in `disassembly`, and 1,095 in `tokenise`. That
  took at most 0.06 s in these Python runs, and 0.18 s in `exchange`.
- `changes-30`: at most 203 flow events, and 0.011 s.

Rebuilding all 366 steps took 0.03–0.23 s for every encoding.

### 5. When everything moves, no encoding helps

In `exchange`, every item moves every step. The flow events already name every item, so `changes`
lists as much as `every`, and even `initial` is 46 MB raw at 5,000 items. No encoding fits a share
link there: the flows alone are too large. Such runs need counted mode, fewer steps, or a file.

## Options for the owner

| Option | Lossless | Share link at 5,000 items | Showing a step | What changes |
| --- | --- | --- | --- | --- |
| A. Keep D18 as it is | yes | no: 39–44 M characters | instant | nothing; links work to about 1,250 items |
| **B. Keep D18; recordings and links carry `changes`** | yes | **yes: 0.41–0.56 M** | instant once expanded | recording format version 2; one encode and one decode function in Python and in the editor; `verify` expands and checks the hash of the canonical trace |
| C. Change D18 to `changes` | yes | yes | replay from the start | semantics 16.11, the engine, the conformance harness and the editor; older recordings fail `verify` |
| D. Change D18 to `changes-30` | yes | no at 5,000 items: 1.8–1.9 M | at most 30 steps of flows | as C |
| E. Go back to the draft, `initial` | **no** | yes | replay from the start | ruled out by finding 1 |

Recommended: B.

- The trace the engine writes, and its hash, stay what D18 defines. So the semantics, the
  conformance cases, recordings already made and the editor's instant scrubbing all stay as they are.
- Only the stored and shared form gets smaller. It is expanded on load, losslessly, and checked
  against the hash.
- This is a change to the recording format, not to the semantics.
- It does not help runs where everything moves every step (finding 5).

## Limits of this study

- The models are synthetic, sized to separate the encodings. No real IFC model has been run.
- The deflate level of the browser's `CompressionStream` is taken to be zlib's default [CONFIRM].
- The editor's link limit of 1.5 million characters was set in phase 3 as a cautious figure for
  browsers, mail and chat tools [CONFIRM].
- Times are Python on the build machine, not the editor in a browser.

## Reproducing

```sh
uv run python studies/d18/run.py --out studies/d18            # the matrix, about 3 minutes
uv run python studies/d18/run.py --workloads disassembly \
  --items 250,500,1000,1250,1500,2000,3000,5000 --no-xz --out studies/d18/sweep
uv run pytest tests/test_d18_study.py
```
