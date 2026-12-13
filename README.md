# mekhane

An ecosystem simulation engine in pure Python for architecture,
engineering and construction. It simulates common-pool resources and token economies, and is planned to
connect to TRACE and to Topologic tokenised digital twins. `mekhane` is a direct transliteration of the Greek word μηχανή, engine.
Owner: Adventurous Systems Ltd.

A diagram of pools, sources, drains, converters, gates, delays, traders, registers, end conditions and
assertions is advanced one step at a time by a pure function, `step(diagram, state, inputs)`. Every
random draw is a counter-based function of the seed, so the same diagram, seed and inputs always give a
byte-identical trace.

Status: phases 1 to 3 are built (core engine and native runner; radCAD and cadCAD backends; a thin
service and a browser editor with recordings, share links, replay and sweeps), and so is the first
iteration of phase 4: items, resources that keep an identity and attributes as they move (schema 0.2).
Next, in this order: units and conservation, components, then the token-engineering work, which covers
parties, the cause of each flow, an influence graph, chain profiles for EVM, Solana and Sui, and policy
nodes for actors who react. [`docs/BUILD_PLAN.md`](docs/BUILD_PLAN.md) has the plan and the state of
each part. The semantics in [`docs/semantics.md`](docs/semantics.md) are normative: the owner signed off
decisions D1 to D20 and open questions Q1 to Q28 on 28 and 29 November 2026, and Q29 to Q59, for the
iterations still to build, on 13 December 2026.

## Quick start

Requires Python 3.11 or 3.12 and [uv](https://docs.astral.sh/uv/); Node 22 for the editor.

```sh
uv sync --all-extras
uv run mekhane run examples/logo.json --steps 3     # pool p reads 7, 14, 28, 56
uv run mekhane validate examples/commons.json
uv run mekhane run examples/grading.json --steps 4  # four beams, each named in the trace
uv run pytest -q
```

### The editor

In two terminals:

```sh
cd service && uv sync && uv run mekhane-service   # API on http://127.0.0.1:8000
cd web && npm install && npm run dev               # editor on http://localhost:5173
```

Open an example, press Step or Play, click interactive nodes, and watch the chart. `npm run build`
produces `web/dist/`, which `mekhane-service` then serves itself on port 8000.

### From Python

```python
from mekhane.runners import NativeRunner
from mekhane.frames import to_frame  # needs the frames extra (pandas)

result = NativeRunner().run(diagram, steps=50, seed=7)
print(result.trace.hash)
frame = to_frame(result)
```

### On radCAD or cadCAD

Each backend is a separate package with its own environment (radCAD is GPL-3.0 and pins numpy 1.26.3):

```sh
cd adapters/mekhane-radcad && uv sync
uv run mekhane run ../../examples/commons.json --steps 20 --backend radcad
```

The same diagram and seed give the same events and final state on every backend.

### In a container

```sh
docker compose up --build   # then open http://localhost:8000
```

One image holds the built editor and the service, runs as a non-root user, and includes ffmpeg for
converting exported videos to MP4 and GIF. It stores nothing: recordings live in files and share links.

## Command line

| Command | Does |
| --- | --- |
| `mekhane validate FILE` | Checks a diagram (or an editor project file) and prints its hash, or lists every problem with its location. |
| `mekhane run FILE --steps N --seed S [--param k=v] [--inputs FILE] [--runs R] [--out FILE]` | Runs it and writes the trace as JSON Lines; prints the trace hash. |
| `mekhane schema` | Prints the diagram JSON Schema. |
| `mekhane hash TRACE` | Prints the SHA-256 of a trace file. |
| `mekhane record PROJECT --steps N [--seed S] [--param k=v] [--inputs FILE] [--out FILE]` | Runs a project and writes a recording: the project, the run's settings and inputs, the trace and its hash. From recording format 2 the trace is stored in compact form, with item positions as arrivals; the hash is of the full trace. |
| `mekhane verify RECORDING` | Re-runs a recording and checks the trace hash; on a mismatch, prints the first differing trace line. Reads recording formats 1 and 2. |

## Layout

| Path | What |
| --- | --- |
| `docs/PLAN.md` | Architecture, phases, acceptance tests. |
| `docs/semantics.md` | The normative behaviour of the engine. |
| `docs/BUILD_PLAN.md` | The build plan for the first engine and editor, and what follows. |
| `src/mekhane/` | The core: `schema`, `semantics`, `trace`, `runners`, `frames`, `cli`. Depends on pydantic only. |
| `service/` | The stateless HTTP API and live stream, which also serves the editor: its own package and environment. |
| `adapters/` | The radCAD and cadCAD backends, each its own package and environment. |
| `web/` | The editor: React 18, Vite, `@xyflow/react`, zustand. |
| `conformance/` | Conformance cases as data, with their format. |
| `examples/` | Example diagrams as editor project files. `grading` and `tokenise` use items (schema 0.2). |
| `e2e/` | Browser tests of the editor, as plain Node scripts. |
| `studies/` | Measured comparisons of design options, each with its harness, models and results; the findings are in `docs/studies/`. |
| `tools/` | Developer tools. `backend_fingerprints.py` compares the three backends across their environments, as CI does. |

## Licence

The repository is licensed in parts. `NOTICE` has the full map and the licences of third-party
components.

| Part | Licence |
| --- | --- |
| The engine: `src/mekhane`, the conformance suite, the backend adapters, studies, examples and tests | Apache-2.0 (`LICENSE`) |
| The editor (`web/`) and the service (`service/`) | AGPL-3.0-or-later, or a commercial licence from Adventurous Systems Ltd (`COMMERCIAL.md`) |
| Documentation (`docs/`) | CC BY 4.0 (`docs/LICENSE`) |

Contributions need a DCO sign-off on each commit and a one-time contributor licence agreement
(`CONTRIBUTING.md`).
